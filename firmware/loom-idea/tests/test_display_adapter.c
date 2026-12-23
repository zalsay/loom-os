#include "loom_display.h"
#include "display_service.h"
#include "freertos/task.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

struct display_service_session_t { int marker; };
struct host_display { int marker; };
struct host_obj { int marker; };
static struct display_service_session_t slot;
static struct host_display display;
static struct host_obj screen_object, label_object;
static const char *scenario;
static uintptr_t current_task = 1;
static int64_t microseconds = 1000000;
static int opens, infos, touches, locks, unlocks, displays, snapshots, closes;
static int nested = -1;
static bool held;
static bool is(const char *name) { return strcmp(scenario, name) == 0; }
TaskHandle_t xTaskGetCurrentTaskHandle(void) { return (TaskHandle_t)current_task; }
int64_t esp_timer_get_time(void) { return microseconds; }
bool display_service_is_started(void) { return !is("missing_baseline"); }
esp_err_t display_service_open(const display_service_session_config_t *c,
                               display_service_session_handle_t *out)
{
    ++opens;
    assert(c->mode == DISPLAY_SERVICE_MODE_EXCLUSIVE_LVGL);
    assert(c->flags == DISPLAY_SERVICE_SESSION_FLAG_RESTORE_DEFAULT_ON_RELEASE);
    assert(!c->cleanup_cb && !c->exit_request_cb && !c->user_ctx);
    assert(strcmp(c->owner_name, "loom-display") == 0);
    *out = is("open_error_null") || is("open_success_null") ? NULL : &slot;
    if (is("late_open")) microseconds += 100000;
    if (is("rollback_open")) --microseconds;
    return is("open_error_null") || is("open_error_handle") ? ESP_FAIL : ESP_OK;
}
esp_err_t display_service_session_get_info(display_service_session_handle_t s,
                                          display_service_info_t *out)
{
    assert(s == &slot); ++infos;
    if (is("reentrancy")) nested = loom_display_probe(LOOM_TEST_UI_TOUCH_READY, 100);
    *out = (display_service_info_t){.width=480,.height=480,.touch_available=!is("missing_touch_info")};
    return is("info_error") ? ESP_FAIL : ESP_OK;
}
esp_err_t display_service_lvgl_touch_registered(bool *out)
{
    ++touches; *out = !is("missing_touch_registration");
    return is("touch_registration_error") ? ESP_ERR_TIMEOUT : ESP_OK;
}
esp_err_t display_service_session_lock(display_service_session_handle_t s)
{
    assert(s == &slot); ++locks;
    if (is("late_lock")) microseconds += 100000;
    held = !is("lock_error");
    return is("lock_error") ? ESP_FAIL : ESP_OK;
}
void display_service_session_unlock(display_service_session_handle_t s)
{ assert(s == &slot && held); held = false; ++unlocks; }
lv_display_t *display_service_session_display(display_service_session_handle_t s)
{ assert(s == &slot && held); ++displays; return is("null_display") ? NULL : &display; }
int32_t lv_display_get_horizontal_resolution(const lv_display_t *d)
{ assert(d == &display && held); return is("geometry_mismatch") ? 479 : 480; }
int32_t lv_display_get_vertical_resolution(const lv_display_t *d)
{ assert(d == &display && held); return 480; }
lv_obj_t *lv_obj_create(lv_obj_t *parent)
{ assert(parent == NULL && held); return &screen_object; }
lv_obj_t *lv_label_create(lv_obj_t *parent)
{ assert(parent == &screen_object && held); return &label_object; }
void lv_label_set_text(lv_obj_t *label, const char *text)
{ assert(label == &label_object && text && held); }
void lv_obj_center(lv_obj_t *obj)
{ assert(obj == &label_object && held); }
void lv_obj_delete(lv_obj_t *obj)
{ assert(obj == &screen_object); }
esp_err_t display_service_session_load_screen_locked(
    display_service_session_handle_t s, lv_obj_t *screen)
{ assert(s == &slot && screen == &screen_object && held); return ESP_OK; }
esp_err_t display_service_session_get_touch_snapshot(display_service_session_handle_t s,
                                                     display_service_touch_snapshot_t *out)
{
    assert(s == &slot && !held); ++snapshots;
    *out = (display_service_touch_snapshot_t){0};
    if (is("snapshot_count")) out->count = CONFIG_ESP_LCD_TOUCH_MAX_POINTS+1;
    if (is("snapshot_bounds") || is("snapshot_negative") || is("snapshot_valid")) {
        out->count = 1;
        out->points[0].x = is("snapshot_negative") ? -1 : is("snapshot_bounds") ? 480 : 479;
        out->points[0].y = 479;
    }
    return is("snapshot_error") ? ESP_FAIL : ESP_OK;
}
esp_err_t display_service_close(display_service_session_handle_t s)
{
    assert(s == &slot && !held); ++closes;
    if (is("late_close")) microseconds += 100000;
    return is("close_error") ? ESP_FAIL : ESP_OK;
}
static loom_display_report_t status(void)
{
    loom_display_report_t r;
    assert(loom_display_status(&r) == LOOM_OK);
    assert(!r.runtime_verified && !r.resources_released_verified);
    return r;
}
static int probe(void) { return loom_display_probe(LOOM_TEST_UI_TOUCH_READY, 100); }

int main(int argc, char **argv)
{
    assert(argc == 2); scenario = argv[1];
    if (is("invalid_budget")) {
        assert(loom_display_init(0) == LOOM_INVALID);
        assert(loom_display_init(10001) == LOOM_INVALID);
        loom_display_report_t r;
        assert(loom_display_status(&r) == LOOM_NOT_READY && !opens);
    }
    if (is("null_task")) {
        current_task = 0;
        assert(loom_display_init(100) == LOOM_INVALID && !opens);
        current_task = 1;
    }
    if (is("negative_clock")) microseconds = -1;
    int initial = loom_display_init(100);
    if (is("missing_baseline")) {
        assert(initial == LOOM_NOT_READY && !opens);
        assert(loom_display_close(100) == LOOM_OK);
        loom_display_report_t r = status();
        assert(r.closed && !r.quarantined && !r.capabilities && !closes);
        assert(r.policy_state == LOOM_OWNER_CLOSED);
    } else if (is("open_error_null") || is("open_error_handle") || is("open_success_null")) {
        assert(initial == LOOM_FAILED && opens == 1 && !infos);
        loom_display_report_t r = status();
        assert(r.quarantined && !r.session_owned && !r.capabilities);
        assert(r.uncertain_handle == is("open_error_handle"));
        assert(loom_display_close(100) == LOOM_NOT_READY && !closes);
        assert(loom_display_init(100) == LOOM_NOT_READY && opens == 1);
    } else if (is("negative_clock")) {
        assert(initial == LOOM_FAILED && !opens && status().quarantined);
    } else if (is("rollback_open")) {
        assert(initial == LOOM_FAILED && !infos && status().session_owned);
        assert(status().quarantined && !status().capabilities);
    } else if (is("late_open")) {
        assert(initial == LOOM_EXPIRED && !infos && status().session_owned);
        assert(status().result == LOOM_EXPIRED && !status().capabilities);
    } else if (is("info_error") || is("missing_touch_info") ||
               is("missing_touch_registration") || is("touch_registration_error")) {
        int wanted = is("info_error") ? LOOM_FAILED :
                     is("touch_registration_error") ? LOOM_EXPIRED : LOOM_UNSUPPORTED;
        assert(initial == wanted && status().session_owned && !status().capabilities);
        if (is("info_error") || is("missing_touch_info")) assert(!touches);
        assert(loom_display_close(100) == LOOM_NOT_READY && closes == 1);
        assert(status().result == wanted); /* close must preserve first failure */
    } else {
        assert(initial == LOOM_OK && opens == 1);
        assert(status().capabilities == LOOM_OWNER_DISPLAY_TOUCH);
        if (is("diagnostic_screen")) {
            assert(loom_display_render_diagnostic(100) == LOOM_OK);
            assert(locks == 1 && unlocks == 1 && displays == 0 && snapshots == 0);
            assert(loom_display_render_diagnostic(100) == LOOM_DUPLICATE);
            assert(status().capabilities == LOOM_OWNER_DISPLAY_TOUCH);
            assert(loom_display_close(100) == LOOM_NOT_READY && closes == 1);
            assert(status().quarantined && !status().session_owned);
            printf("PASS %s\n", scenario);
            return 0;
        }
        if (is("wrong_task") || is("wrong_close_task")) {
            current_task = 2;
            loom_display_report_t r;
            assert(probe() == LOOM_INVALID && loom_display_close(100) == LOOM_INVALID);
            assert(loom_display_status(&r) == LOOM_INVALID);
            assert(!locks && !closes); current_task = 1;
        }
        if (is("clock_rollback") || is("microsecond_rollback")) {
            microseconds -= is("clock_rollback") ? 1000 : 1;
            loom_display_report_t r = status();
            assert(r.result == LOOM_FAILED && !r.capabilities && r.quarantined);
            assert(probe() == LOOM_NOT_READY && !locks);
        } else if (is("close_error") || is("late_close")) {
            int expected = is("close_error") ? LOOM_FAILED : LOOM_EXPIRED;
            assert(loom_display_close(100) == expected);
            loom_display_report_t r = status();
            assert(r.result == LOOM_OK && r.close_result == expected && r.quarantined && !r.capabilities);
            assert(r.session_owned == is("close_error"));
            assert(r.service_close_ok == is("late_close"));
            assert(loom_display_close(100) == LOOM_DUPLICATE && closes == 1);
        } else {
            if (is("wrong_test")) assert(loom_display_probe(999,100) == LOOM_UNSUPPORTED && !locks);
            if (is("duplicate_init")) assert(loom_display_init(100) == LOOM_DUPLICATE && opens == 1);
            if (is("null_status")) assert(loom_display_status(NULL) == LOOM_INVALID);
            int result = probe();
            if (is("lock_error")) assert(result == LOOM_FAILED && locks == 1 && !unlocks && !displays);
            else if (is("late_lock")) assert(result == LOOM_EXPIRED && locks == unlocks && !displays && !snapshots);
            else if (is("null_display") || is("geometry_mismatch") || is("snapshot_error") ||
                     is("snapshot_count") || is("snapshot_bounds") || is("snapshot_negative")) {
                assert(result == LOOM_FAILED && locks == unlocks);
                if (is("null_display") || is("geometry_mismatch")) assert(!snapshots);
            } else {
                assert(result == LOOM_OK && locks == 1 && unlocks == 1 && snapshots == 1);
                if (is("duplicate_probe")) assert(probe() == LOOM_DUPLICATE && locks == 1);
                if (is("reentrancy")) assert(nested == LOOM_BUSY);
            }
            loom_display_report_t prior = status();
            assert(loom_display_close(100) == LOOM_NOT_READY && closes == 1);
            loom_display_report_t r = status();
            assert(r.result == prior.result && r.service_close_ok && r.quarantined);
            assert(!r.session_owned && !r.capabilities && !r.closed);
            assert(loom_display_close(100) == LOOM_DUPLICATE && closes == 1);
            assert(probe() == LOOM_NOT_READY && loom_display_init(100) == LOOM_NOT_READY);
        }
    }
    printf("PASS %s\n", scenario);
    return 0;
}
