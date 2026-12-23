/* Real confirmation join with fake clock/panel/OTA. No board transport. */
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "esp_ota_ops.h"

enum { ESP_OK, ESP_ERR_TIMEOUT, ESP_ERR_INVALID_STATE };
enum { LOOM_DIAG_PENDING = 1, LOOM_DIAG_COMPLETE, LOOM_DIAG_FAILED };
typedef struct { int state, generation; uint64_t ticket; } loom_diag_status_t;
typedef struct { bool touch_available; } display_service_info_t;
typedef void lv_display_t;
typedef void lua_State;

static struct { void *display; } s_resident_launcher = { (void *)1 };
static bool touch, system, pending, owner;
static unsigned arm_calls, poll_calls, accept_calls;
static int mode;
static int64_t t;
static const esp_partition_t partition = {0};

static int64_t esp_timer_get_time(void) { return t += 1000; }
static bool loom_system_vfs_mounted(void) { return system; }
static int display_service_session_get_info(void *session, display_service_info_t *info)
{
    assert(session == s_resident_launcher.display);
    info->touch_available = touch;
    return ESP_OK;
}
static int display_service_lvgl_touch_registered(bool *registered)
{
    *registered = touch;
    return ESP_OK;
}
static const esp_partition_t *esp_ota_get_running_partition(void) { return &partition; }
static esp_err_t esp_ota_get_state_partition(const esp_partition_t *p, esp_ota_img_states_t *s)
{
    assert(p == &partition);
    if (mode == 11) return ESP_ERR_INVALID_STATE;
    *s = pending ? ESP_OTA_IMG_PENDING_VERIFY : ESP_OTA_IMG_VALID;
    return ESP_OK;
}
static int loom_borrow_lvgl_arm_first(lua_State *vm, void *session, int64_t deadline, lv_display_t **out)
{
    assert(vm && session == s_resident_launcher.display && deadline > t);
    ++arm_calls;
    if (!owner) return ESP_ERR_INVALID_STATE;
    *out = (void *)2;
    return ESP_OK;
}
static int loom_diag_launcher_poll(lv_display_t *display, loom_diag_status_t *r)
{
    assert(display == (void *)2 && arm_calls == 1);
    ++poll_calls;
    *r = (loom_diag_status_t){LOOM_DIAG_COMPLETE, 1, 2};
    if (mode == 1) r->state = LOOM_DIAG_FAILED;
    if (mode == 2) { r->state = LOOM_DIAG_PENDING; r->ticket = 0; }
    if (mode == 3 && poll_calls == 1) touch = false;
    if (mode == 4 && poll_calls >= 2) return ESP_ERR_INVALID_STATE;
    if (mode == 5 && poll_calls == 2) t += INT64_C(5000000);
    if (mode == 6 && poll_calls == 1) system = false;
    return ESP_OK;
}
static bool loom_diag_has_receipt(const loom_diag_status_t *r)
{ return r->state == LOOM_DIAG_COMPLETE && r->ticket != 0; }
static int loom_launcher_accept_once(void)
{
    assert(arm_calls == 1 && poll_calls == 2 && touch && pending && system);
    ++accept_calls;
    return ESP_OK;
}
static void vTaskDelay(int ticks) { assert(ticks == 1); }
#define ESP_LOGI test_log
#define TAG "fake"
static void test_log(const char *tag, const char *format, ...) { (void)tag; (void)format; }
static const char *esp_err_to_name(int error) { return error ? "error" : "ok"; }
#include "loom_launcher_confirm.inc"

int main(void)
{
    for (int i = 0; i <= 11; ++i) {
        mode = i;
        owner = i != 7;
        touch = i != 8;
        system = i != 9;
        pending = i != 10;
        t = arm_calls = poll_calls = accept_calls = 0;
        const bool ready = launcher_first_frame((lua_State *)3);
        assert(ready == (i == 0 || i >= 10));
        assert(accept_calls == (i == 0 ? 1u : 0u));
    }
}
