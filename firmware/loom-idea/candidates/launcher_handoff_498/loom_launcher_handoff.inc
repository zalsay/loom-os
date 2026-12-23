/* Included inside loom_display.c; runs under its existing owner admission. */
#include "loom_launcher_handoff.h"
#include "loom_home_lvgl.h"

static struct {
    loom_launcher_key_t key;
    display_service_session_handle_t borrowed;
    loom_launcher_release_locked_fn release;
    void *ctx;
    loom_diag_status_t boot;
    bool consumed;
} launcher;

static bool launcher_display_ready(void)
{
    return !report.closed && !report.quarantined && acquired &&
           policy.state == LOOM_OWNER_READY && diagnostic_screen;
}

int loom_display_launcher_begin(loom_launcher_key_t key,
    loom_launcher_release_locked_fn release, void *ctx,
    display_service_session_handle_t *borrowed)
{
    if (!borrowed) return LOOM_INVALID;
    *borrowed = NULL;
    if (!key.job || !key.vm || !release) return LOOM_INVALID;
    int result = enter(false);
    if (result != LOOM_OK) return result;
    if (launcher.key.job) return leave(LOOM_DUPLICATE);
    if (!launcher_display_ready()) return leave(LOOM_NOT_READY);

    esp_err_t error = display_service_session_lock(session);
    if (error != ESP_OK) return leave(map_error(error));
    lv_display_t *display = display_service_session_display(session);
    loom_diag_status_t boot = {0};
    error = loom_diag_boot_receipt_locked(display, diagnostic_screen, &boot);
    display_service_session_unlock(session);
    result = checked(error);
    if (result != LOOM_OK) return leave(result);
    launcher.key = key;
    launcher.borrowed = session;
    launcher.release = release;
    launcher.ctx = ctx;
    launcher.boot = boot;
    *borrowed = session;
    return leave(LOOM_OK);
}

static int home_time(int64_t deadline)
{
    uint64_t now;
    int result = clock_ms(&now);
    return result == LOOM_OK && last_us >= deadline ? LOOM_EXPIRED : result;
}

static int home_wait(lv_display_t *display, int64_t deadline,
                     loom_diag_status_t *out)
{
    for (;;) {
        int result = home_time(deadline);
        if (result != LOOM_OK) return result;
        loom_diag_status_t receipt = {0};
        const esp_err_t error = loom_diag_home_poll(display, &receipt);
        result = home_time(deadline);
        if (result != LOOM_OK) return result;
        if (error != ESP_OK && error != ESP_ERR_TIMEOUT) {
            loom_diag_note_esp(&out->failure, LOOM_PHASE_FRAME_POLL, error);
            return map_error(error);
        }
        if (error == ESP_OK && receipt.state != LOOM_DIAG_PENDING) {
            if (receipt.failure.phase) out->failure = receipt.failure;
            if (receipt.state == LOOM_DIAG_TIMEOUT) return LOOM_EXPIRED;
            if (!loom_diag_has_receipt(&receipt) ||
                    receipt.generation != launcher.boot.generation ||
                    receipt.ticket <= launcher.boot.ticket) return LOOM_FAILED;
            *out = receipt;
            return LOOM_OK;
        }
        vTaskDelay(1);
    }
}

static int home_load_locked(lv_display_t *display, int64_t deadline,
                            loom_diag_status_t *out)
{
    if (!display || lv_display_get_screen_active(display) != diagnostic_screen) {
        loom_diag_note(&out->failure, LOOM_PHASE_FRAME_OWNER, LOOM_REASON_STATE, 0);
        return LOOM_FAILED;
    }
    lv_display_t *previous = lv_display_get_default();
    lv_display_set_default(display);
    lv_obj_t *screen = lv_obj_create(NULL);
    lv_display_set_default(previous);
    lv_obj_t *label = screen ? lv_label_create(screen) : NULL;
    if (!label) {
        if (screen) lv_obj_delete(screen);
        loom_diag_note(&out->failure, LOOM_PHASE_SCREEN_CREATE, LOOM_REASON_ALLOCATION, 0);
        return LOOM_FAILED;
    }
    lv_obj_set_style_bg_color(screen, lv_color_hex(0x14202c), 0);
    lv_obj_set_style_text_color(label, lv_color_hex(0xffffff), 0);
    lv_label_set_text(label, "LOOM IDEA\nHome");
    lv_obj_align(label, LV_ALIGN_TOP_LEFT, 40, 92);
    lv_obj_set_style_transform_scale_x(label, 512, 0);
    lv_obj_set_style_transform_scale_y(label, 512, 0);

    int result = home_time(deadline);
    bool loaded = false;
    if (result == LOOM_OK) {
        esp_err_t error = loom_diag_home_arm_locked(display, screen, deadline);
        loom_diag_note_esp(&out->failure, LOOM_PHASE_FRAME_ARM, error);
        result = map_error(error);
        if (result == LOOM_OK) {
            error = display_service_session_load_screen_locked(session, screen);
            loaded = error == ESP_OK;
            loom_diag_note_esp(&out->failure, LOOM_PHASE_SCREEN_LOAD, error);
            result = map_error(error);
        }
    }
    if (!loaded) {
        loom_diag_home_abandon_locked(display, screen);
        lv_obj_delete(screen);
    }
    return result;
}

int loom_display_launcher_finish(loom_launcher_key_t key, uint32_t budget,
                                  loom_launcher_exit_t *out)
{
    if (!out) return LOOM_INVALID;
    *out = (loom_launcher_exit_t){.result = LOOM_INVALID};
    if (!key.job || !key.vm || !budget || budget > 8000) return LOOM_INVALID;
    int result = enter(false);
    if (result != LOOM_OK) return out->result = result;
    if (key.job != launcher.key.job || key.vm != launcher.key.vm)
        return leave(out->result = LOOM_NOT_READY);
    if (launcher.consumed) return leave(out->result = LOOM_DUPLICATE);
    if (!launcher_display_ready() || session != launcher.borrowed)
        return leave(out->result = LOOM_NOT_READY);

    launcher.consumed = true;
    uint64_t now;
    const int64_t span = (int64_t)budget * 1000;
    result = clock_ms(&now);
    if (result == LOOM_OK && last_us > INT64_MAX - span) result = LOOM_FAILED;
    const int64_t deadline = result == LOOM_OK ? last_us + span : 0;
    lv_display_t *display = NULL;
    if (result == LOOM_OK) {
        const esp_err_t error = display_service_session_lock(session);
        result = map_error(error);
        if (error == ESP_OK) {
            result = home_time(deadline);
            if (result == LOOM_OK) {
                display = display_service_session_display(session);
                if (!display || display != lv_obj_get_display(diagnostic_screen)) {
                    result = LOOM_FAILED;
                } else {
                    out->cleanup_called = true;
                    out->cleanup_error = launcher.release(key, session, diagnostic_screen, launcher.ctx);
                    out->cleanup_complete = out->cleanup_error == ESP_OK;
                    result = home_time(deadline);
                    if (result == LOOM_OK) result = map_error(out->cleanup_error);
                    if (result == LOOM_OK)
                        result = home_load_locked(display, deadline, &out->home);
                }
            }
            display_service_session_unlock(session);
        }
    }
    if (result == LOOM_OK) result = home_wait(display, deadline, &out->home);
    if (result != LOOM_OK) {
        report.quarantined = true;
        out->home.state = result == LOOM_EXPIRED ? LOOM_DIAG_TIMEOUT : LOOM_DIAG_FAILED;
        out->home.result = (uint8_t)result;
    }
    return leave(out->result = result);
}
