/* Replaces only the display profile's diagnostic render entry. */
#include "esp_lv_adapter.h"
#include "loom_diag_lvgl.h"

int loom_display_render_diagnostic(uint32_t budget, loom_diag_status_t *out)
{
    if (!out) return LOOM_INVALID;
    *out = (loom_diag_status_t){.state = LOOM_DIAG_FAILED, .result = LOOM_INVALID};
    if (!budget_valid(budget)) return LOOM_INVALID;
    int result = enter(false);
    if (result != LOOM_OK) return (out->result = result);
    if (report.closed || report.quarantined || !acquired ||
            policy.state != LOOM_OWNER_READY)
        return leave(out->result = LOOM_NOT_READY);
    if (diagnostic_screen != NULL) return leave(out->result = LOOM_DUPLICATE);

    const int64_t limit_us = (int64_t)budget * 1000;
    uint64_t now;
    if (clock_ms(&now) != LOOM_OK || last_us > INT64_MAX - limit_us)
        return leave(report.result = out->result = LOOM_FAILED);
    const int64_t deadline_us = last_us + limit_us;
    report.last_stage = "diagnostic_screen";
    lv_display_t *display = NULL;
    esp_err_t error = display_service_session_lock(session);
    result = checked(error);
    if (error == ESP_OK) {
        if (result == LOOM_OK && last_us >= deadline_us) result = LOOM_EXPIRED;
        if (result == LOOM_OK) {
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
                error = loom_diag_arm_locked(display, screen, deadline_us);
                result = checked(error);
                if (result == LOOM_OK) {
                    error = display_service_session_load_screen_locked(session, screen);
                    /* Never delete an active screen after a late clock result. */
                    if (error == ESP_OK) diagnostic_screen = screen;
                    result = checked(error);
                }
            } else {
                result = LOOM_FAILED;
            }
            if (screen && diagnostic_screen != screen) {
                loom_diag_abandon_locked(display, screen);
                lv_obj_delete(screen);
            }
        }
        /* The stock session lock wraps this adapter lock. Pair a successful
         * lock even if the session ceased to be valid before this point. */
        esp_lv_adapter_unlock();
    }

    /* Poll nonblocking; let the native LVGL task render and obtain the exact
     * presenter completion. The Iris status worker does not enter this path. */
    loom_diag_status_t receipt = {0};
    report.last_stage = "diagnostic_first_frame";
    while (result == LOOM_OK) {
        if (clock_ms(&now) != LOOM_OK) { result = LOOM_FAILED; break; }
        if (last_us >= deadline_us) { result = LOOM_EXPIRED; break; }
        error = loom_diag_poll(display, &receipt);
        if (clock_ms(&now) != LOOM_OK) { result = LOOM_FAILED; break; }
        if (last_us >= deadline_us) { result = LOOM_EXPIRED; break; }
        if (error != ESP_OK && error != ESP_ERR_TIMEOUT) {
            result = map_error(error);
            break;
        }
        if (error == ESP_OK && receipt.state != LOOM_DIAG_PENDING) {
            if (receipt.state == LOOM_DIAG_TIMEOUT) result = LOOM_EXPIRED;
            else if (receipt.state != LOOM_DIAG_COMPLETE || !receipt.ticket ||
                     !receipt.generation) result = LOOM_FAILED;
            break;
        }
        vTaskDelay(1);
    }
    if (result == LOOM_OK) {
        *out = receipt;
    } else {
        report.quarantined = true;
        report.result = result;
        *out = (loom_diag_status_t){
            .state = result == LOOM_EXPIRED ? LOOM_DIAG_TIMEOUT : LOOM_DIAG_FAILED,
            .result = (uint8_t)result,
        };
    }
    return leave(result);
}
