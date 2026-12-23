/* Exact generated runner and exact borrowed adapter with real Lua. Screen
 * driver, 498 Home result, and stock LVGL primitives are deterministic fakes. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "lua.h"
#include "lauxlib.h"
#include "loom_control.h"
#include "loom_system_assets.h"
#include "loom_launcher_runner.h"
#include "host_assets.inc"

struct lv_display_t { lv_obj_t *active; };
struct lv_obj_t { lv_display_t *display; };
typedef void *TaskHandle_t;
enum { pdTRUE = 1, pdFALSE = 0, LUA_LVGL_OBJ_SCREEN = 9 };
static lv_display_t panel, other;
static lv_obj_t boot = {&panel}, root = {&panel}, wrong = {&panel};
static lv_display_t *default_display;
static int64_t now_us;
static bool locked, cleanup_lock, mutex_failure, no_home, rogue, no_touch, expire, missing_asset;
static unsigned detach_calls, park_calls, close_calls, home_calls, ticks;
static char session_identity, task_identity, mutex_identity;
static display_service_session_handle_t const live_session = &session_identity;
static struct {
    void *mutex;
    lua_State *runtime_owner;
    display_service_session_handle_t display_session;
    lv_display_t *display;
    lv_obj_t *root_screen;
    bool runtime_initialized, task_stop;
    void *records, *event_queue_head, *event_queue_tail, *pending_unrefs, *fonts, *draw_buf;
    int width, height;
} s_lvgl;

static TaskHandle_t xTaskGetCurrentTaskHandle(void) { return &task_identity; }
static int64_t esp_timer_get_time(void) { return now_us; }
static int xSemaphoreTake(void *m, int ticks_to_wait)
{
    assert(m == &mutex_identity && !ticks_to_wait && locked && !cleanup_lock);
    if (mutex_failure) return pdFALSE;
    cleanup_lock = true;
    return pdTRUE;
}
static void xSemaphoreGive(void *m)
{ assert(m == &mutex_identity && cleanup_lock && locked); cleanup_lock = false; }
static esp_err_t lua_lvgl_lock(void)
{
    assert(!locked);
    s_lvgl.mutex = &mutex_identity;
    locked = true;
    return ESP_OK;
}
static void lua_lvgl_unlock(void) { assert(locked && !cleanup_lock); locked = false; }
static int lua_lvgl_error_esp(lua_State *vm, const char *what, esp_err_t err)
{ return luaL_error(vm, "%s (%d)", what, err); }
static lv_display_t *display_service_session_display(display_service_session_handle_t session)
{ assert(locked); return session == live_session ? &panel : NULL; }
static esp_err_t display_service_session_load_screen_locked(display_service_session_handle_t session,
                                                             lv_obj_t *screen)
{
    assert(locked && session == live_session && screen && screen->display == &panel);
    if (screen == &boot) { assert(cleanup_lock); ++park_calls; }
    panel.active = screen;
    return ESP_OK;
}
static lv_display_t *lv_display_get_default(void) { assert(locked); return default_display; }
static void lv_display_set_default(lv_display_t *d) { assert(locked); default_display = d; }
static lv_obj_t *lv_obj_create(lv_obj_t *parent)
{ assert(!parent && locked && default_display == &panel); return &root; }
static void lv_obj_delete(lv_obj_t *obj) { assert(locked && obj != panel.active); }
static int lv_display_get_horizontal_resolution(lv_display_t *d) { assert(d == &panel); return 480; }
static int lv_display_get_vertical_resolution(lv_display_t *d) { assert(d == &panel); return 480; }
static lv_obj_t *lv_display_get_screen_active(lv_display_t *d) { assert(locked); return d->active; }
static lv_display_t *lv_obj_get_display(lv_obj_t *obj) { assert(locked); return obj->display; }

static int fixture_tick(lua_State *vm)
{
    assert(!locked && vm == s_lvgl.runtime_owner && s_lvgl.runtime_initialized);
    ++ticks;
    if (expire) now_us += 100000;
    return 0;
}
static int forward_widget_call(lua_State *vm)
{
    int args = lua_gettop(vm);
    lua_pushvalue(vm, lua_upvalueindex(1));
    lua_insert(vm, 1);
    lua_call(vm, args, LUA_MULTRET);
    return lua_gettop(vm);
}
static int luaopen_lvgl(lua_State *vm)
{
    lua_pushcfunction(vm, fixture_tick);
    lua_setglobal(vm, "fixture_tick");
    assert(luaL_loadbufferx(vm, (const char *)widget_source, sizeof(widget_source), "widgets", "t") == LUA_OK);
    lua_call(vm, 0, 1);
    const char *names[] = {"container", "label", "button", "process_events"};
    for (size_t i = 0; i < sizeof(names) / sizeof(names[0]); ++i) {
        lua_getfield(vm, -1, names[i]);
        assert(lua_isfunction(vm, -1));
        lua_pushcclosure(vm, forward_widget_call, 1);
        lua_setfield(vm, -2, names[i]);
    }
    return 1;
}
static bool lua_lvgl_push_obj_ex(lua_State *vm, lv_obj_t *obj, int type, bool owned)
{
    assert(locked && !owned && obj == &root && type == LUA_LVGL_OBJ_SCREEN);
    assert(luaL_loadstring(vm, "return {clean=function()end,get_size=function()return 480,480 end,"
        "set_style=function()return true end,load=function()return true end}") == LUA_OK);
    lua_call(vm, 0, 1);
    s_lvgl.records = obj;
    return true;
}
static void lua_lvgl_release_runtime_locked(void)
{
    assert(locked && cleanup_lock && s_lvgl.runtime_owner && panel.active == &boot &&
           s_lvgl.root_screen == &root && park_calls == 1);
    ++detach_calls;
    s_lvgl.runtime_initialized = false;
    s_lvgl.runtime_owner = NULL;
    s_lvgl.root_screen = NULL;
    s_lvgl.display = NULL;
    s_lvgl.records = NULL;
}
static esp_err_t display_service_session_get_info(display_service_session_handle_t session,
                                                  display_service_info_t *out)
{ assert(!locked && session == live_session); out->touch_available = !no_touch; return ESP_OK; }
static esp_err_t display_service_lvgl_touch_registered(bool *out)
{ assert(!locked && panel.active == &root); *out = true; return ESP_OK; }
loom_system_result_t loom_system_read(const char *path, size_t len, loom_system_view_t *out)
{
    for (size_t i = 0; i < sizeof(host_assets) / sizeof(host_assets[0]); ++i) {
        if (strlen(host_assets[i].path) == len && !memcmp(host_assets[i].path, path, len)) {
            if (missing_asset && !strcmp(path, "/system/ui/launcher.lua"))
                return LOOM_SYSTEM_NOT_FOUND;
            *out = (loom_system_view_t){host_assets[i].data, host_assets[i].size};
            return LOOM_SYSTEM_OK;
        }
    }
    assert(!"unexpected SYSTEM asset");
    return LOOM_SYSTEM_NOT_FOUND;
}

#include "loom_borrow_lvgl.inc"

static void close_observed(lua_State *vm)
{
    assert(!locked && !cleanup_lock && !s_lvgl.runtime_owner && !s_loom_borrow.vm &&
           home_calls == 1);
    ++close_calls;
    lua_close(vm);
}

#define lua_close close_observed
#include "loom_launcher_runner.inc"
#undef lua_close

static loom_launcher_release_locked_fn release;
static void *release_ctx;
static loom_launcher_key_t launch_key;
int loom_display_launcher_begin(loom_launcher_key_t key, loom_launcher_release_locked_fn fn,
                                 void *ctx, display_service_session_handle_t *out)
{
    assert(!locked && key.job == 79 && key.vm && !launch_key.job);
    launch_key = key;
    release = fn;
    release_ctx = ctx;
    *out = live_session;
    assert(release(key, live_session, &boot, release_ctx) == ESP_ERR_INVALID_STATE);
    return LOOM_OK;
}

int loom_display_launcher_finish(loom_launcher_key_t key, uint32_t ms, loom_launcher_exit_t *out)
{
    assert(!locked && key.job == launch_key.job && key.vm == launch_key.vm &&
           s_manual_launcher.returned && ms == 500);
    if (rogue) panel.active = &wrong;
    locked = true;
    assert(release((loom_launcher_key_t){3, key.vm}, live_session, &boot, release_ctx) == ESP_ERR_INVALID_STATE);
    out->cleanup_called = true;
    out->cleanup_error = release(key, live_session, &boot, release_ctx);
    locked = false;
    out->cleanup_complete = out->cleanup_error == ESP_OK;
    if (!out->cleanup_complete || no_home) return out->result = LOOM_FAILED;
    ++home_calls;
    out->home = (loom_diag_status_t){.ticket = 55, .generation = 7, .state = LOOM_DIAG_COMPLETE};
    return out->result = LOOM_OK;
}

enum { OK, MUTEX, ROGUE, NO_HOME, NO_TOUCH, STOP, MISSING };
static void test(int scenario)
{
    panel.active = &boot;
    default_display = &other;
    now_us = 1000;
    assert(!locked && !cleanup_lock);
    mutex_failure = scenario == MUTEX;
    rogue = scenario == ROGUE;
    no_home = scenario == NO_HOME;
    no_touch = scenario == NO_TOUCH;
    expire = scenario == STOP;
    missing_asset = scenario == MISSING;
    detach_calls = park_calls = close_calls = home_calls = ticks = 0;
    memset(&s_lvgl, 0, sizeof(s_lvgl));
    memset(&s_loom_borrow, 0, sizeof(s_loom_borrow));
    memset(&s_manual_launcher, 0, sizeof(s_manual_launcher));
    launch_key = (loom_launcher_key_t){0};  /* Reset permitted only in the fixture. */
    atomic_flag_clear(&s_manual_attempt);

    loom_launcher_run_t result, again;
    int ret = loom_launcher_run_once(79, 50, 500, &result);
    const bool kept = mutex_failure || rogue || no_home;
    const bool mounted = !no_touch && !missing_asset;
    assert(ret == (scenario == OK ? LOOM_OK : expire ? LOOM_EXPIRED : LOOM_FAILED));
    assert(result.vm_closed == !kept && result.vm_retained == kept && close_calls == (unsigned)!kept);
    assert(result.handoff.cleanup_called && result.handoff.cleanup_complete == (!mutex_failure && !rogue));
    assert(loom_diag_has_receipt(&result.handoff.home) == !kept && home_calls == (unsigned)!kept);
    assert(detach_calls == (unsigned)(mounted && !mutex_failure && !rogue) && park_calls == detach_calls);
    assert(ticks == (unsigned)mounted && default_display == &other && !locked && !cleanup_lock);
    assert(loom_launcher_run_once(80, 50, 500, &again) == LOOM_DUPLICATE);
    if (kept) {
        assert(s_manual_launcher.vm != NULL && (no_home || s_lvgl.runtime_owner == s_manual_launcher.vm));
        /* Test-only reclamation: no real display resources behind the fake. */
        lua_close(s_manual_launcher.vm);
    }
    const char *name[] = {"normal exit", "cleanup lock blocked", "stale screen", "no Home receipt",
                          "touch unconfirmed", "stop wins", "fixed SYSTEM asset missing"};
    printf("PASS %s\n", name[scenario]);
}

int main(void)
{
    for (int scenario = OK; scenario <= MISSING; ++scenario) test(scenario);
    return 0;
}
