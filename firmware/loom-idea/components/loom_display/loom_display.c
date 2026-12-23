#include "loom_display.h"
#include "display_service.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include <stdatomic.h>

static atomic_uintptr_t task_id;
static atomic_flag entered = ATOMIC_FLAG_INIT;
static loom_owner_t policy;
static loom_display_report_t report;
static display_service_session_handle_t session;
static bool acquired, clock_seen;
static int64_t last_us;
static lv_obj_t *diagnostic_screen;

static bool budget_valid(uint32_t budget)
{ return budget && budget <= LOOM_OWNER_MAX_BUDGET_MS; }

static int enter(bool bind)
{
    uintptr_t actor = (uintptr_t)xTaskGetCurrentTaskHandle();
    if (!actor) return LOOM_INVALID;
    uintptr_t expected = 0;
    if (bind) (void)atomic_compare_exchange_strong(&task_id, &expected, actor);
    uintptr_t owner = atomic_load(&task_id);
    if (!owner) return LOOM_NOT_READY;
    if (actor != owner) return LOOM_INVALID;
    if (atomic_flag_test_and_set(&entered)) return LOOM_BUSY;
    if (!policy.owner_token) (void)loom_owner_bind(&policy, actor);
    return LOOM_OK;
}

static int leave(int result)
{ atomic_flag_clear(&entered); return result; }

static uintptr_t actor(void) { return atomic_load(&task_id); }

static int clock_ms(uint64_t *now)
{
    int64_t us = esp_timer_get_time();
    if (us < 0 || (clock_seen && us < last_us)) {
        report.quarantined = true;
        return LOOM_FAILED;
    }
    last_us = us;
    clock_seen = true;
    *now = (uint64_t)us / 1000;
    return LOOM_OK;
}

static int check_time(void)
{
    uint64_t now;
    int result = clock_ms(&now);
    if (result == LOOM_OK) {
        if (policy.state == LOOM_OWNER_NEEDS_CLEANUP) return policy.result;
        result = loom_owner_poll(&policy, actor(), now);
    }
    return result;
}

static int map_error(esp_err_t error)
{
    if (error == ESP_OK) return LOOM_OK;
    if (error == ESP_ERR_TIMEOUT) return LOOM_EXPIRED;
    if (error == ESP_ERR_NOT_SUPPORTED) return LOOM_UNSUPPORTED;
    return LOOM_FAILED;
}

static int checked(esp_err_t error)
{
    if (error != ESP_OK && report.backend_error == ESP_OK)
        report.backend_error = error;
    int timed = check_time();
    return timed != LOOM_OK ? timed : map_error(error);
}

static int finish(int result, bool init)
{
    uint64_t now;
    int timed = clock_ms(&now);
    if (timed != LOOM_OK) result = timed;
    else if (policy.state == (init ? LOOM_OWNER_INITIALIZING : LOOM_OWNER_PROBING))
        result = init ? loom_owner_finish_init(&policy, actor(), now, result,
                                               result == LOOM_OK ? LOOM_OWNER_DISPLAY_TOUCH : 0) :
                        loom_owner_finish_probe(&policy, actor(), now, result);
    report.result = result;
    return leave(result);
}

static int inspect_info(void)
{
    display_service_info_t info = {0};
    report.last_stage = "get_info";
    int result = checked(display_service_session_get_info(session, &info));
    if (result != LOOM_OK) return result;
    if (!info.width || !info.height || !info.touch_available) return LOOM_UNSUPPORTED;
    report.width = info.width;
    report.height = info.height;
    bool registered = false;
    report.last_stage = "touch_registered";
    result = checked(display_service_lvgl_touch_registered(&registered));
    if (result != LOOM_OK) return result;
    return registered ? LOOM_OK : LOOM_UNSUPPORTED;
}

int loom_display_init(uint32_t budget)
{
    if (!budget_valid(budget)) return LOOM_INVALID;
    int result = enter(true);
    if (result != LOOM_OK) return result;
    if (report.closed || report.quarantined) return leave(LOOM_NOT_READY);
    uint64_t now;
    if (clock_ms(&now) != LOOM_OK) return leave(report.result = LOOM_FAILED);
    result = loom_owner_begin_init(&policy, actor(), now, budget);
    if (result != LOOM_OK) return leave(result);
    report.last_stage = "baseline_check";
    bool started = display_service_is_started();
    result = check_time();
    if (result != LOOM_OK) return finish(result, true);
    if (!started) return finish(LOOM_NOT_READY, true);
    const display_service_session_config_t config = {
        .owner_name = "loom-display", .mode = DISPLAY_SERVICE_MODE_EXCLUSIVE_LVGL,
        .flags = DISPLAY_SERVICE_SESSION_FLAG_RESTORE_DEFAULT_ON_RELEASE,
    };
    report.last_stage = "open";
    report.open_attempted = true; /* consume BEFORE external work */
    esp_err_t error = display_service_open(&config, &session);
    acquired = error == ESP_OK && session != NULL;
    if (error != ESP_OK || !session) {
        /* NULL on failure cannot prove that upstream freed its private slot.
         * An error+non-NULL handle is not trusted ownership either. */
        report.quarantined = true;
        result = checked(error);
        return finish(result == LOOM_OK ? LOOM_FAILED : result, true);
    }
    result = checked(error);
    if (result == LOOM_OK) result = inspect_info();
    return finish(result, true);
}

int loom_display_render_diagnostic(uint32_t budget)
{
    if (!budget_valid(budget)) return LOOM_INVALID;
    int result = enter(false);
    if (result != LOOM_OK) return result;
    if (report.closed || report.quarantined || !acquired ||
            policy.state != LOOM_OWNER_READY) {
        return leave(LOOM_NOT_READY);
    }
    if (diagnostic_screen != NULL) return leave(LOOM_DUPLICATE);

    uint64_t start, end;
    if (clock_ms(&start) != LOOM_OK) return leave(report.result = LOOM_FAILED);
    if (start > UINT64_MAX - budget) return leave(report.result = LOOM_INVALID);
    report.last_stage = "diagnostic_screen";
    esp_err_t error = display_service_session_lock(session);
    result = checked(error);
    if (result == LOOM_OK) {
        lv_obj_t *screen = lv_obj_create(NULL);
        lv_obj_t *label = screen != NULL ? lv_label_create(screen) : NULL;
        if (label != NULL) {
            lv_label_set_text(label, "LOOM IDEA\nDISPLAY OWNER READY");
            lv_obj_center(label);
            error = display_service_session_load_screen_locked(session, screen);
            result = checked(error);
            if (result == LOOM_OK) diagnostic_screen = screen;
        } else {
            result = LOOM_FAILED;
        }
        if (result != LOOM_OK && screen != NULL) lv_obj_delete(screen);
        display_service_session_unlock(session);
        int timed = check_time();
        if (timed != LOOM_OK) result = timed;
    }
    if (clock_ms(&end) != LOOM_OK) result = LOOM_FAILED;
    else if (end - start >= budget) result = LOOM_EXPIRED;
    if (result != LOOM_OK) {
        report.quarantined = true;
        report.result = result;
    }
    return leave(result);
}

int loom_display_probe(uint16_t test_id, uint32_t budget)
{
    if (!budget_valid(budget)) return LOOM_INVALID;
    int result = enter(false);
    if (result != LOOM_OK) return result;
    if (report.closed || report.quarantined || !acquired) return leave(LOOM_NOT_READY);
    uint64_t now;
    if (clock_ms(&now) != LOOM_OK) return leave(report.result = LOOM_FAILED);
    result = loom_owner_begin_probe(&policy, actor(), test_id, now, budget);
    if (result != LOOM_OK) return leave(result);
    result = inspect_info();
    if (result != LOOM_OK) return finish(result, false);
    report.last_stage = "session_lock";
    esp_err_t error = display_service_session_lock(session);
    result = checked(error);
    if (error == ESP_OK) {
        /* Even a late lock receipt MUST be paired. No other LVGL calls if late. */
        if (result == LOOM_OK) {
            report.last_stage = "locked_geometry";
            lv_display_t *display = display_service_session_display(session);
            if (!display || lv_display_get_horizontal_resolution(display) != report.width ||
                lv_display_get_vertical_resolution(display) != report.height)
                result = LOOM_FAILED;
        }
        display_service_session_unlock(session);
        int timed = check_time();
        if (timed != LOOM_OK) result = timed;
    }
    if (result != LOOM_OK) return finish(result, false);
    report.last_stage = "touch_snapshot";
    display_service_touch_snapshot_t snapshot = {0};
    result = checked(display_service_session_get_touch_snapshot(session, &snapshot));
    if (result == LOOM_OK) {
        if (snapshot.count > CONFIG_ESP_LCD_TOUCH_MAX_POINTS) result = LOOM_FAILED;
        else for (unsigned i = 0; i < snapshot.count; ++i)
            if (snapshot.points[i].x < 0 || snapshot.points[i].y < 0 ||
                snapshot.points[i].x >= report.width || snapshot.points[i].y >= report.height)
                result = LOOM_FAILED;
    }
    /* Snapshot/registration is NOT evidence of a physical touch or a UI frame. */
    return finish(result, false);
}

int loom_display_close(uint32_t budget)
{
    if (!budget_valid(budget)) return LOOM_INVALID;
    int result = enter(false);
    if (result != LOOM_OK) return result;
    if (report.close_attempted) return leave(LOOM_DUPLICATE);
    if (!policy.init_attempted) return leave(LOOM_NOT_READY);
    report.close_attempted = true;
    report.quarantined = true; /* revoke before the potentially blocking close */
    uint64_t start, end;
    if (clock_ms(&start) != LOOM_OK) return leave(report.close_result = LOOM_FAILED);
    if (!report.open_attempted) {
        /* No session operation was attempted; there is no adapter-owned work. */
        result = loom_owner_begin_cleanup(&policy, actor(), true);
        if (result == LOOM_OK) result = loom_owner_finish_cleanup(&policy, actor(), LOOM_OK);
        report.closed = result == LOOM_OK;
        report.quarantined = !report.closed;
        return leave(report.close_result = result);
    }
    if (!acquired) return leave(report.close_result = LOOM_NOT_READY);
    report.last_stage = "close";
    esp_err_t error = display_service_close(session);
    report.close_backend_error = error;
    report.service_close_ok = error == ESP_OK;
    if (error == ESP_OK) { session = NULL; acquired = false; }
    result = clock_ms(&end);
    if (result == LOOM_OK && end - start >= budget) result = LOOM_EXPIRED;
    if (result == LOOM_OK) result = error == ESP_OK ? LOOM_NOT_READY : map_error(error);
    /* No begin_cleanup(true)/finish_cleanup(OK): upstream teardown ignores
     * errors, and even ESP_OK does not supply a full resource-release receipt.
     * Keep the singleton quarantined forever; preserve init/probe result. */
    return leave(report.close_result = result);
}

int loom_display_status(loom_display_report_t *out)
{
    if (!out) return LOOM_INVALID;
    int result = enter(false);
    if (result != LOOM_OK) return result;
    if (!report.quarantined && !report.closed && policy.state == LOOM_OWNER_READY) {
        result = check_time();
        if (result != LOOM_OK) report.result = result;
    }
    *out = report;
    out->policy_state = policy.state;
    out->capabilities = report.quarantined || report.closed ? 0 : loom_owner_capabilities(&policy);
    out->session_owned = acquired;
    out->uncertain_handle = session != NULL && !acquired;
    out->resources_released_verified = false;
    out->runtime_verified = false;
    return leave(LOOM_OK);
}
