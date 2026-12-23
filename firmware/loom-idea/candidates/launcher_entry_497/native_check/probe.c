/* Host probe: pinned 496 functions are included verbatim by verify.py.
 * The two mutexes, producer timing, and final widget free are test doubles. */
#include "display_present_lease.h"
#include <assert.h>
#include <inttypes.h>
#include <stdio.h>
#include <string.h>

typedef void *SemaphoreHandle_t;
typedef struct lua_State { int unused; } lua_State;
typedef struct { int unused; } esp_display_presenter_t;
typedef struct display_service_session_t *display_service_session_handle_t;
typedef void (*display_service_session_cleanup_cb_t)(display_service_session_handle_t, void *);
typedef int display_service_mode_t;
typedef struct {
    unsigned flags;
    display_service_session_cleanup_cb_t cleanup_cb, exit_request_cb;
    void *user_ctx;
} display_service_session_config_t;
struct display_service_session_t {
    bool active, closing, lvgl_paused;
    unsigned flags;
    display_service_mode_t mode;
    char owner_name[32];
    uint32_t producer_generation;
    display_service_session_cleanup_cb_t cleanup_cb, exit_request_cb;
    void *cleanup_user_ctx;
    SemaphoreHandle_t raw_io_mutex, raw_render_mutex;
};
typedef struct {
    esp_err_t (*quiesce)(void *ctx, uint32_t timeout_ms);
    esp_err_t (*activate)(void *ctx, esp_display_presenter_t *p, uint32_t generation);
} display_service_present_producer_ops_t;
typedef struct {
    const void *identity;
    const display_service_present_producer_ops_t *ops;
    void *ctx;
} display_service_present_producer_t;
static struct {
    struct display_service_session_t sessions[1];
    SemaphoreHandle_t present_handoff_mutex;
    esp_display_presenter_t *presenter;
    display_service_present_producer_t baseline_producer, exclusive_producer;
    display_present_lease_t present_lease;
} s_display;
static struct {
    bool runtime_initialized;
    SemaphoreHandle_t mutex;
    lua_State *runtime_owner;
    display_service_session_handle_t display_session;
} s_lvgl;
static char s_lvgl_job_id[32] = "fixture-job";
static char handoff_mutex, lvgl_mutex, home;
static esp_display_presenter_t presenter;
static lua_State vm;
static bool handoff_held, lvgl_held, fail_cleanup;
static unsigned releases, pauses;

enum { DISPLAY_SERVICE_MODE_EXCLUSIVE_LVGL = 1, DISPLAY_SERVICE_MODE_EXCLUSIVE_RAW = 2 };
#define DISPLAY_SERVICE_OWNER_NAME_LEN 32
#define DISPLAY_SERVICE_PRESENT_HANDOFF_TIMEOUT_MS 1000
#define pdTRUE 1
#define pdMS_TO_TICKS(ms) (ms)
static const char *const TAG = "fixture";
static void log_discard(const char *tag, const char *fmt, ...) { (void)tag; (void)fmt; }
#define ESP_LOGE(...) log_discard(__VA_ARGS__)
#define ESP_LOGI(...) log_discard(__VA_ARGS__)
#define ESP_LOGW(...) log_discard(__VA_ARGS__)
#define ESP_RETURN_ON_FALSE(test, err, ...) do { if (!(test)) { log_discard(__VA_ARGS__); return (err); } } while (0)
#define ESP_RETURN_ON_ERROR(exp, ...) do { esp_err_t err_ = (exp); if (err_ != ESP_OK) { log_discard(__VA_ARGS__); return err_; } } while (0)

static int xSemaphoreTake(SemaphoreHandle_t mutex, uint32_t ms)
{
    assert(ms);
    if (mutex == &handoff_mutex) {
        assert(!handoff_held);
        handoff_held = true;
    } else {
        assert(mutex == &lvgl_mutex && !lvgl_held);
        if (fail_cleanup && !s_lvgl.runtime_initialized) return 0;
        lvgl_held = true;
    }
    return pdTRUE;
}
static void xSemaphoreGive(SemaphoreHandle_t mutex)
{
    if (mutex == &handoff_mutex) { assert(handoff_held); handoff_held = false; }
    else { assert(mutex == &lvgl_mutex && lvgl_held); lvgl_held = false; }
}
static void vSemaphoreDelete(SemaphoreHandle_t mutex) { assert(mutex == NULL); }
static esp_err_t lua_lvgl_lock(void)
{ return xSemaphoreTake(s_lvgl.mutex, 1000) == pdTRUE ? ESP_OK : ESP_ERR_TIMEOUT; }
static void lua_lvgl_unlock(void) { xSemaphoreGive(s_lvgl.mutex); }
static void lua_lvgl_release_runtime_locked(void)
{
    assert(lvgl_held);
    ++releases;
    s_lvgl.runtime_owner = NULL;
}
static esp_err_t esp_lv_adapter_pause(uint32_t ms) { assert(ms); ++pauses; return ESP_OK; }
static bool display_service_session_slot_contains(display_service_session_handle_t session)
{ return session == &s_display.sessions[0]; }
static bool display_service_session_valid_internal(display_service_session_handle_t session)
{ return display_service_session_slot_contains(session) && session->active; }
static esp_err_t display_service_recover_baseline(uint32_t ms)
{ (void)ms; assert(!"fault recovery is outside this probe"); return ESP_ERR_INVALID_STATE; }
static const char *esp_err_to_name(esp_err_t err) { (void)err; return "fixture"; }

#include "frozen_paths.inc"

static esp_err_t exclusive_quiesce(void *ctx, uint32_t ms)
{ assert(ctx == &s_display.sessions[0] && ms && handoff_held); return ESP_OK; }
static esp_err_t exclusive_activate(void *ctx, esp_display_presenter_t *p, uint32_t gen)
{ assert(ctx == &s_display.sessions[0] && p == &presenter && gen); return ESP_OK; }

int main(int argc, char **argv)
{
    assert(argc == 2);
    const bool contention = strcmp(argv[1], "contention") == 0;
    const bool control = strcmp(argv[1], "control") == 0;
    fail_cleanup = strcmp(argv[1], "cleanup_timeout") == 0;
    assert(contention || control || fail_cleanup);
    static const display_service_present_producer_ops_t home_ops = {
        .quiesce = baseline_quiesce, .activate = baseline_activate,
    };
    static const display_service_present_producer_ops_t launcher_ops = {
        .quiesce = exclusive_quiesce, .activate = exclusive_activate,
    };
    display_service_session_handle_t slot = &s_display.sessions[0];
    s_display.presenter = &presenter;
    s_display.present_handoff_mutex = &handoff_mutex;
    s_display.baseline_producer = (display_service_present_producer_t){&home, &home_ops, NULL};
    s_display.exclusive_producer = (display_service_present_producer_t){slot, &launcher_ops, slot};
    display_present_lease_init(&s_display.present_lease);
    assert(display_present_lease_activate(&s_display.present_lease, slot, &slot->producer_generation) == ESP_OK);
    const uint32_t outgoing = slot->producer_generation;
    slot->active = true;
    slot->mode = DISPLAY_SERVICE_MODE_EXCLUSIVE_LVGL;
    slot->cleanup_cb = lua_lvgl_session_cleanup_cb;
    s_lvgl.runtime_initialized = true;
    s_lvgl.runtime_owner = &vm;
    s_lvgl.display_session = slot;
    s_lvgl.mutex = &lvgl_mutex;

    if (contention) {
        display_service_session_handle_t second = slot;
        display_service_session_config_t cfg = {0};
        assert(display_service_session_alloc_internal(DISPLAY_SERVICE_MODE_EXCLUSIVE_LVGL,
            &cfg, "new-launcher", &second) == ESP_ERR_INVALID_STATE);
        assert(second == NULL && slot->active && !handoff_held);
        puts("OBSERVED diagnostic exclusive slot rejects a second LVGL owner");
        return 0;
    }
    assert(lua_lvgl_deinit_runtime() == ESP_OK);
    assert(s_lvgl.display_session == NULL && !slot->active && !handoff_held && !lvgl_held && pauses == 1);
    assert(s_display.present_lease.active_producer == &home);
    assert(s_display.present_lease.generation != outgoing);
    /* The actual 496 baseline callback is a no-op. Neither the call above
     * nor the committed generation is a repaint acknowledgement. */
    if (control) {
        assert(releases == 1 && s_lvgl.runtime_owner == NULL && s_lvgl_job_id[0] == '\0');
        puts("OBSERVED normal cleanup and lease return; 496 baseline has no repaint");
    } else {
        assert(releases == 0 && s_lvgl.runtime_owner == &vm && s_lvgl_job_id[0] != '\0');
        lua_lvgl_exit_cleanup(&vm);
        assert(releases == 0 && s_lvgl.runtime_owner == &vm);
        puts("OBSERVED cleanup timeout: deinit returns OK, Lua owner retained, exit hook does not retry");
    }
    return 0;
}
