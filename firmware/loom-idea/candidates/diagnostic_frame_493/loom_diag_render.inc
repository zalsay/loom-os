/* Replaces only the display profile's diagnostic render entry. */
#include "esp_lv_adapter.h"
#include "loom_diag_lvgl.h"

static int render_rejected(loom_diag_status_t *out, int result, uint8_t reason)
{
    loom_diag_note(&out->failure, LOOM_PHASE_RENDER_ENTRY, reason, 0);
    out->result = (uint8_t)result;
    return result;
}

int loom_display_render_diagnostic(uint32_t budget, loom_diag_status_t *out)
{
    if (!out) return LOOM_INVALID;
    *out = (loom_diag_status_t){.state = LOOM_DIAG_FAILED, .result = LOOM_INVALID};
    if (!budget_valid(budget)) return render_rejected(out, LOOM_INVALID, LOOM_REASON_STATE);
    int result = enter(false);
    if (result != LOOM_OK) return render_rejected(out, result, LOOM_REASON_STATE);
    if (report.closed || report.quarantined || !acquired ||
            policy.state != LOOM_OWNER_READY)
        return leave(render_rejected(out, LOOM_NOT_READY, LOOM_REASON_STATE));
    if (diagnostic_screen != NULL)
        return leave(render_rejected(out, LOOM_DUPLICATE, LOOM_REASON_STATE));

    const int64_t limit_us = (int64_t)budget * 1000;
    uint64_t now;
    if (clock_ms(&now) != LOOM_OK || last_us > INT64_MAX - limit_us) {
        report.result = LOOM_FAILED;
        return leave(render_rejected(out, LOOM_FAILED, LOOM_REASON_CLOCK));
    }
    const int64_t deadline_us = last_us + limit_us;
    report.last_stage = "diagnostic_screen";
    lv_display_t *display = NULL;
    esp_err_t error = display_service_session_lock(session);
    loom_diag_note_esp(&out->failure, LOOM_PHASE_RENDER_LOCK, error);
    result = checked(error);
    if (error == ESP_OK) {
        if (result == LOOM_OK && last_us >= deadline_us) result = LOOM_EXPIRED;
        if (result != LOOM_OK) {
            loom_diag_note(&out->failure, LOOM_PHASE_RENDER_LOCK,
                           result == LOOM_EXPIRED ? LOOM_REASON_DEADLINE : LOOM_REASON_CLOCK, 0);
        } else {
            display = display_service_session_display(session);
            lv_obj_t *screen = NULL;
            if (display) {
                lv_display_t *previous = lv_display_get_default();
                lv_display_set_default(display);
                screen = lv_obj_create(NULL);
                lv_display_set_default(previous);
            }
            lv_obj_t *label = screen ? lv_label_create(screen) : NULL;
            if (label) {
                lv_label_set_text(label, "LOOM IDEA\nDISPLAY DIAGNOSTIC");
                lv_obj_center(label);
                report.last_stage = "diagnostic_arm";
                error = loom_diag_arm_locked(display, screen, deadline_us);
                loom_diag_note_esp(&out->failure, LOOM_PHASE_FRAME_ARM, error);
                result = checked(error);
                if (result != LOOM_OK)
                    loom_diag_note(&out->failure, LOOM_PHASE_FRAME_ARM, LOOM_REASON_CLOCK, 0);
                if (result == LOOM_OK) {
                    report.last_stage = "diagnostic_load";
                    error = display_service_session_load_screen_locked(session, screen);
                    /* Never delete an active screen after a late clock result. */
                    if (error == ESP_OK) diagnostic_screen = screen;
                    loom_diag_note_esp(&out->failure, LOOM_PHASE_SCREEN_LOAD, error);
                    result = checked(error);
                    if (result != LOOM_OK)
                        loom_diag_note(&out->failure, LOOM_PHASE_SCREEN_LOAD, LOOM_REASON_CLOCK, 0);
                }
            } else {
                loom_diag_note(&out->failure, LOOM_PHASE_SCREEN_CREATE,
                               display ? LOOM_REASON_ALLOCATION : LOOM_REASON_MISSING, 0);
                result = LOOM_FAILED;
            }
            if (screen && diagnostic_screen != screen) {
                loom_diag_abandon_locked(display, screen);
                lv_obj_delete(screen);
            }
        }
        esp_lv_adapter_unlock();
    }

    /* The adapter ledger is copied under the existing LVGL mutex. A busy
     * nonblocking poll is not a backend failure. Keep the deadline and exact
     * ticket gate even when a diagnostic reason is available. */
    loom_diag_status_t receipt = {0};
    if (result == LOOM_OK) report.last_stage = "diagnostic_first_frame";
    while (result == LOOM_OK) {
        if (clock_ms(&now) != LOOM_OK) { result = LOOM_FAILED; break; }
        if (last_us >= deadline_us) { result = LOOM_EXPIRED; break; }
        error = loom_diag_poll(display, &receipt);
        if (error == ESP_OK && receipt.failure.phase) out->failure = receipt.failure;
        if (error != ESP_OK && error != ESP_ERR_TIMEOUT)
            loom_diag_note_esp(&out->failure, LOOM_PHASE_FRAME_POLL, error);
        if (clock_ms(&now) != LOOM_OK) { result = LOOM_FAILED; break; }
        if (last_us >= deadline_us) { result = LOOM_EXPIRED; break; }
        if (error != ESP_OK && error != ESP_ERR_TIMEOUT) {
            result = map_error(error);
            break;
        }
        if (error == ESP_OK && receipt.state != LOOM_DIAG_PENDING) {
            if (receipt.state == LOOM_DIAG_TIMEOUT) result = LOOM_EXPIRED;
            else if (!loom_diag_has_receipt(&receipt) || receipt.failure.phase) result = LOOM_FAILED;
            if (result == LOOM_FAILED)
                loom_diag_note(&out->failure, LOOM_PHASE_FRAME_POLL, LOOM_REASON_RECEIPT, 0);
            break;
        }
        vTaskDelay(1);
    }
    if (result == LOOM_OK) {
        *out = receipt;
    } else {
        report.quarantined = true;
        report.result = result;
        loom_diag_note(&out->failure, LOOM_PHASE_FRAME_POLL,
                       result == LOOM_EXPIRED ? LOOM_REASON_DEADLINE : LOOM_REASON_CLOCK, 0);
        out->state = result == LOOM_EXPIRED ? LOOM_DIAG_TIMEOUT : LOOM_DIAG_FAILED;
        out->result = (uint8_t)result;
    }
    return leave(result);
}
