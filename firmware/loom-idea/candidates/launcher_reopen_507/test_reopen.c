/* Generated 507 owner, runner, adapter, ledgers and RPC, with real Lua.
 * Only SDK clock/OTA, physical LVGL primitives and presenter are simulated. */
#include <assert.h>
#include <stdatomic.h>
#include <stdio.h>
#include <string.h>
#include "esp_iris.h"
#include "lauxlib.h"
#include "loom_control.h"
#include "loom_system_assets.h"
#include "loom_launcher_runner.h"
#include "host_assets.inc"

struct lv_display_t { lv_obj_t *active; };
struct lv_obj_t { lv_display_t *display; };
typedef struct { lv_obj_t *screen; int code; } lv_event_t;
typedef void *TaskHandle_t;
enum { LV_EVENT_CLICKED = 1, LV_ALIGN_CENTER, LV_RESULT_OK, pdTRUE = 1, pdFALSE = 0,
       LUA_LVGL_OBJ_SCREEN = 9 };
static lv_display_t panel;
static lv_obj_t boot = {&panel}, root = {&panel}, home = {&panel}, widget = {&panel};
static lv_display_t *def = &panel;
static char owner, other, mutex;
static bool locked, cleanup_lock, lease_valid = true, release_fail, stale;
static void *task = &owner;
static void *xTaskGetCurrentTaskHandle(void) { return task; }
static uintptr_t actor(void) { return (uintptr_t)&owner; }
static unsigned creates, closes, opens, detaches, parks, proofs, ota_reads, ota_accepts;
static uint64_t ticket;
static int64_t ticks = 1000;
static const char *widgets;
static void (*clicked)(lv_event_t *);
static esp_iris_status_t status = {
    .started = true, .session_ready = true, .transport = ESP_IRIS_TRANSPORT_KIND_USB,
    .boot_id = UINT64_C(0x123456789a), .session_id = 19,
};
static int64_t esp_timer_get_time(void) { return ticks; }
esp_err_t esp_iris_get_status(esp_iris_status_t *out) { *out = status; return ESP_OK; }
typedef int portMUX_TYPE;
#define portMUX_INITIALIZER_UNLOCKED 0
#define portENTER_CRITICAL(l) do { assert(!*(l)); *(l) = 1; } while (0)
#define portEXIT_CRITICAL(l) do { assert(*(l)); *(l) = 0; } while (0)
enum { LOOM_IRIS_SERVICE = 0x4c4f, LOOM_RPC_STATUS = 1 };
#include "loom_launcher_control.inc"

static uint8_t reply[LOOM506_REPLY_BYTES];
static size_t reply_size;
static esp_err_t rpc(const uint8_t *payload, size_t size)
{
    const esp_iris_rpc_request_t r = {
        .service_id = LOOM_IRIS_SERVICE, .method_id = LOOM_RPC_STATUS,
        .payload = payload, .payload_size = size,
    };
    return loom506_rpc(&r, reply, sizeof(reply), &reply_size);
}
static void get(unsigned view, unsigned outcome)
{
    const uint8_t q = 1;
    assert(rpc(&q, 1) == ESP_OK && reply_size == sizeof(reply) &&
           reply[0] == 1 && reply[1] == view && reply[2] == outcome &&
           loom506_read(reply + 4, 8) == status.boot_id && !loom506_read(reply + 20, 4));
}
static void request(uint8_t *p, unsigned action)
{
    memset(p, 0, LOOM506_QUERY_BYTES);
    p[0] = 1; p[1] = action;
    loom506_write(p + 4, status.boot_id, 8);
    loom506_write(p + 12, loom506.revision, 4);
}
static void submit(unsigned action)
{
    uint8_t p[LOOM506_QUERY_BYTES];
    request(p, action);
    assert(rpc(p, sizeof(p)) == ESP_OK && reply[2] == LOOM506_QUEUED);
    assert(rpc(p, sizeof(p)) == ESP_ERR_INVALID_STATE && !reply_size);
}

enum { ESP_DISPLAY_PRESENT_CONTRACT_PARTITION, ESP_DISPLAY_PRESENT_FAULT_NONE };
typedef int esp_display_present_fault_reason_t;
typedef struct {
    lv_display_t *lv_disp;
    bool fault, frame_active;
    struct { int contract, width, height; } caps;
    struct {
        unsigned producer_generation;
        bool (*validate_generation)(void *, uint32_t);
        void *validation_user_ctx, *presenter;
    } cfg;
} esp_lv_adapter_display_node_t;
typedef struct { int x1, y1, x2, y2; } lvgl_present_area_t;
static bool valid(void *ctx, uint32_t generation)
{ assert(!ctx); return lease_valid && generation == 7; }
static esp_lv_adapter_display_node_t node = {
    .lv_disp = &panel, .caps = {ESP_DISPLAY_PRESENT_CONTRACT_PARTITION, 480, 480},
    .cfg = {7, valid, NULL, &panel},
};
static esp_lv_adapter_display_node_t *lvgl_present_find_node(lv_display_t *d)
{ assert(locked); return d == &panel ? &node : NULL; }
static esp_err_t esp_display_presenter_get_fault_reason(void *p, int *fault)
{ assert(locked && p == &panel); *fault = ESP_DISPLAY_PRESENT_FAULT_NONE; return ESP_OK; }
static esp_err_t loom_diag_present_commit_exact(void *p, uint32_t ms, uint64_t *out)
{
    assert(locked && p == &panel && ms && ms <= 1000);
    if (panel.active == &root && opens == 2)
        get(LOOM507_OPENING, LOOM506_RUNNING);
    ++proofs;
    *out = stale && panel.active == &root ? ticket : ++ticket;
    return ESP_OK;
}
static esp_err_t esp_lv_adapter_lock(int ms)
{ (void)ms; assert(!locked); locked = true; return ESP_OK; }
static void esp_lv_adapter_unlock(void) { assert(locked && !cleanup_lock); locked = false; }
static lv_obj_t *lv_display_get_screen_active(lv_display_t *d) { assert(locked); return d->active; }
static lv_display_t *lv_obj_get_display(lv_obj_t *obj) { assert(locked); return obj->display; }
static lv_display_t *lv_display_get_default(void) { return def; }
static void lv_display_set_default(lv_display_t *d) { def = d; }
static lv_obj_t *lv_obj_create(lv_obj_t *parent)
{
    assert(!parent && locked && def == &panel && panel.active == &boot);
    if (opens > parks) return &root;
    ++creates;
    return &home;
}
static lv_obj_t *lv_label_create(lv_obj_t *p) { assert(p == &home || p == &widget); return &widget; }
static lv_obj_t *lv_button_create(lv_obj_t *p) { assert(p == &home); return &widget; }
static lv_obj_t *lv_event_get_user_data(lv_event_t *e) { return e->screen; }
static int lv_event_get_code(lv_event_t *e) { return e->code; }
static void *lv_obj_add_event_cb(lv_obj_t *o, void (*fn)(lv_event_t *), int code, void *data)
{ assert(o == &widget && code == LV_EVENT_CLICKED && data == &home && !clicked); clicked = fn; return data; }
static void lv_obj_delete(lv_obj_t *o) { assert(locked && o != panel.active); }
static int lv_color_hex(int x) { return x; }
static void lv_obj_set_style_bg_color(lv_obj_t *o, int c, int sel) { assert(o == &home && c && !sel); }
static void loom_large_text(lv_obj_t *o, const char *s) { assert(o == &widget && *s); }
static void lv_obj_align(lv_obj_t *o, int a, int x, int y)
{ assert(o == &widget && a == LV_ALIGN_CENTER && !x && y); }
static void lv_obj_set_size(lv_obj_t *o, int w, int h) { assert(o == &widget && w == 280 && h == 72); }
static void lv_obj_center(lv_obj_t *o) { assert(o == &widget); }
static int lv_obj_invalidate(lv_obj_t *o) { assert(locked && o == panel.active); return LV_RESULT_OK; }
static void lv_obj_update_layout(lv_obj_t *o) { assert(locked && o == panel.active); }

#include "loom_diag_lvgl.inc"

static void vTaskDelay(int delay)
{
    assert(delay == 1);
    ticks += 1000;
    assert(esp_lv_adapter_lock(0) == ESP_OK);
    esp_err_t error = ESP_OK;
    loom_diag_begin(&node);
    const lvgl_present_area_t full = {0, 0, 479, 479};
    loom_diag_region(&node, &full);
    (void)loom_diag_commit(&node, &error);
    loom_diag_cancel(&node, LOOM_PHASE_FRAME_RASTER, error);
    esp_lv_adapter_unlock();
}

enum { LOOM_OWNER_READY = 9 };
static struct { bool closed, quarantined; } report;
static struct { int state; } policy = {LOOM_OWNER_READY};
static display_service_session_handle_t session = &panel;
static bool acquired = true, entered;
static lv_obj_t *diagnostic_screen = &boot;
static int64_t last_us;
static int enter(bool bind)
{ assert(!bind && !entered && task == &owner); entered = true; return LOOM_OK; }
static int leave(int r) { assert(entered); entered = false; return r; }
static int clock_ms(uint64_t *now) { last_us = ticks; *now = ticks / 1000; return LOOM_OK; }
static int map_error(esp_err_t e)
{ return e == ESP_OK ? LOOM_OK : e == ESP_ERR_TIMEOUT ? LOOM_EXPIRED : LOOM_FAILED; }
static int checked(esp_err_t e) { return map_error(e); }
static esp_err_t display_service_session_lock(display_service_session_handle_t s)
{ assert(s == session); return esp_lv_adapter_lock(0); }
static void display_service_session_unlock(display_service_session_handle_t s)
{ assert(s == session); esp_lv_adapter_unlock(); }
static lv_display_t *display_service_session_display(display_service_session_handle_t s)
{ assert(s == session && locked); return &panel; }
static esp_err_t display_service_session_load_screen_locked(display_service_session_handle_t s, lv_obj_t *o)
{
    assert(s == session && locked);
    if (o == &root) assert(panel.active == &boot);
    if (o == &boot && cleanup_lock) { assert(panel.active == &root); ++parks; }
    if (o == &home) assert(panel.active == &boot);
    panel.active = o;
    return ESP_OK;
}
#include "loom_launcher_handoff.inc"

static struct {
    void *mutex;
    lua_State *runtime_owner;
    display_service_session_handle_t display_session;
    lv_display_t *display;
    lv_obj_t *root_screen;
    bool runtime_initialized, task_stop;
    void *records, *event_queue_head, *event_queue_tail, *pending_unrefs, *fonts, *draw_buf;
    int width, height;
} s_lvgl = {.mutex = &mutex};
static int xSemaphoreTake(void *m, int wait)
{
    assert(m == &mutex && !wait && locked && !cleanup_lock);
    if (release_fail) return pdFALSE;
    cleanup_lock = true;
    return pdTRUE;
}
static void xSemaphoreGive(void *m) { assert(m == &mutex && cleanup_lock); cleanup_lock = false; }
static esp_err_t lua_lvgl_lock(void) { return esp_lv_adapter_lock(0); }
static void lua_lvgl_unlock(void) { esp_lv_adapter_unlock(); }
static int lua_lvgl_error_esp(lua_State *vm, const char *what, esp_err_t e)
{ return luaL_error(vm, "%s (%d)", what, e); }
static int lv_display_get_horizontal_resolution(lv_display_t *d) { assert(d == &panel); return 480; }
static int lv_display_get_vertical_resolution(lv_display_t *d) { assert(d == &panel); return 480; }
static void lua_lvgl_release_runtime_locked(void)
{
    assert(locked && cleanup_lock && panel.active == &boot && s_lvgl.root_screen == &root);
    ++detaches;
    memset(&s_lvgl, 0, sizeof(s_lvgl));
    s_lvgl.mutex = &mutex;
}
static int fixture_tick(lua_State *vm)
{
    assert(!locked && vm == s_lvgl.runtime_owner && s_lvgl.runtime_initialized && ticket >= 2);
    if (opens == 2) get(LOOM506_LAUNCHER, LOOM506_APPLIED);
    if (opens == 3) get(LOOM506_LAUNCHER, LOOM506_APPLIED);
    return 0;
}
static int widget_call(lua_State *vm)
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
    assert(luaL_dofile(vm, widgets) == LUA_OK);
    lua_pushvalue(vm, -1);
    lua_setglobal(vm, "widget_fixture");
    const char *api[] = {"container", "label", "button", "process_events"};
    for (unsigned i = 0; i < sizeof(api) / sizeof(api[0]); ++i) {
        lua_getfield(vm, -1, api[i]);
        assert(lua_isfunction(vm, -1));
        lua_pushcclosure(vm, widget_call, 1);
        lua_setfield(vm, -2, api[i]);
    }
    return 1;
}
static bool lua_lvgl_push_obj_ex(lua_State *vm, lv_obj_t *o, int type, bool owned)
{
    assert(locked && !owned && o == &root && type == LUA_LVGL_OBJ_SCREEN);
    lua_getglobal(vm, "widget_fixture");
    lua_getfield(vm, -1, "fixture_widget");
    lua_remove(vm, -2);
    lua_call(vm, 0, 1);
    s_lvgl.records = o;
    return true;
}
static esp_err_t display_service_session_get_info(display_service_session_handle_t s, display_service_info_t *out)
{ assert(s == session && !locked); out->touch_available = true; return ESP_OK; }
static esp_err_t display_service_lvgl_touch_registered(bool *out)
{ assert(panel.active == &root && !locked); *out = true; return ESP_OK; }
static bool loom_system_vfs_mounted(void) { return true; }
loom_system_result_t loom_system_read(const char *p, size_t len, loom_system_view_t *out)
{
    for (unsigned i = 0; i < sizeof(host_assets) / sizeof(host_assets[0]); ++i)
        if (strlen(host_assets[i].path) == len && !memcmp(host_assets[i].path, p, len)) {
            *out = (loom_system_view_t){host_assets[i].data, host_assets[i].size};
            return LOOM_SYSTEM_OK;
        }
    return LOOM_SYSTEM_NOT_FOUND;
}
#include "loom_borrow_lvgl.inc"
#include "esp_ota_ops.h"
static const esp_partition_t partition;
static const esp_partition_t *esp_ota_get_running_partition(void)
{ ++ota_reads; return &partition; }
static esp_err_t esp_ota_get_state_partition(const esp_partition_t *p, esp_ota_img_states_t *out)
{ assert(p == &partition); *out = ESP_OTA_IMG_PENDING_VERIFY; return ESP_OK; }
esp_err_t loom_launcher_accept_once(void) { assert(proofs == 2 && !locked); ++ota_accepts; return ESP_OK; }
#define ESP_LOGI(...) ((void)0)
#define ESP_LOGE(...) ((void)0)
static lua_State *counted_newstate(void) { ++opens; return luaL_newstate(); }
static void counted_close(lua_State *vm)
{
    assert(!locked && !s_loom_borrow.vm && !s_lvgl.runtime_owner);
    ++closes;
    lua_close(vm);
}
#define luaL_newstate counted_newstate
#define lua_close counted_close
#include "loom_launcher_runner.inc"
#undef lua_close

int main(int argc, char **argv)
{
    assert(argc == 3);
    widgets = argv[2];
    panel.active = &boot;
    assert(esp_lv_adapter_lock(0) == ESP_OK);
    assert(loom_diag_arm_locked(&panel, &boot, ticks + 8000) == ESP_OK);
    esp_lv_adapter_unlock();
    vTaskDelay(1);
    loom_diag_status_t archive;
    assert(loom_diag_poll(&panel, &archive) == ESP_OK && archive.ticket == 1);
    uint8_t p[LOOM506_QUERY_BYTES];
    request(p, LOOM507_REOPEN);
    assert(rpc(p, sizeof(p)) == ESP_ERR_INVALID_STATE && !loom507_claim_open(true));

    loom_launcher_run_t result;
    assert(loom_launcher_run_once(1, 100, &result) == LOOM_OK && result.vm_closed);
    assert(result.handoff.home.ticket == 3 && creates == 1 && opens == 1 && closes == 1);
    get(LOOM506_IDEA_HOME, LOOM506_NONE);
    request(p, LOOM507_REOPEN);
    p[4] ^= 1;
    assert(rpc(p, sizeof(p)) == ESP_ERR_INVALID_STATE);
    request(p, LOOM507_REOPEN);
    submit(LOOM507_REOPEN);
    ticks += LOOM506_TTL_US;
    assert(!loom507_claim_open(false));
    get(LOOM506_IDEA_HOME, LOOM506_EXPIRED);
    assert(rpc(p, sizeof(p)) == ESP_ERR_INVALID_STATE);
    submit(LOOM507_REOPEN);
    status.session_id++;
    assert(!loom507_claim_open(false));
    get(LOOM506_IDEA_HOME, LOOM506_EXPIRED);
    assert(esp_lv_adapter_lock(0) == ESP_OK);
    clicked(&(lv_event_t){&home, LV_EVENT_CLICKED});
    esp_lv_adapter_unlock();
    task = &other;
    assert(!loom_display_take_home_open());
    task = &owner;
    submit(LOOM507_REOPEN);
    assert(loom507_claim_open(loom_display_take_home_open()));
    assert(!loom_display_take_home_open() && !loom507_claim_open(true));
    get(LOOM507_OPENING, LOOM506_RUNNING);

    stale = !strcmp(argv[1], "stale");
    release_fail = !strcmp(argv[1], "failed_release");
    if (!strcmp(argv[1], "wrong_home")) panel.active = &boot;
    if (!strcmp(argv[1], "lost_lease")) lease_valid = false;
    const int run = loom_launcher_run_once(2, 100, &result);
    if (!strcmp(argv[1], "cycle")) {
        assert(run == LOOM_OK && result.vm_closed && result.handoff.home.ticket == 5);
        get(LOOM506_IDEA_HOME, LOOM506_APPLIED);
        assert(esp_lv_adapter_lock(0) == ESP_OK);
        clicked(&(lv_event_t){&home, LV_EVENT_CLICKED});
        esp_lv_adapter_unlock();
        assert(loom507_claim_open(loom_display_take_home_open()));
        assert(loom_launcher_run_once(3, 100, &result) == LOOM_OK && result.vm_closed);
        assert(result.handoff.home.ticket == 7 && creates == 1 && closes == 3 && detaches == 3);
        assert(loom_diag_home_poll(&panel, &archive) == ESP_OK && archive.ticket == 7);
        display_service_session_handle_t borrowed;
        assert(loom_display_launcher_begin((loom_launcher_key_t){2, &root},
            launcher_native_release, NULL, &borrowed) == LOOM_DUPLICATE);
        get(LOOM506_IDEA_HOME, LOOM506_APPLIED);
    } else {
        assert(run != LOOM_OK && opens == 2);
        /* The platform publishes a failure for both pre-bind and post-bind rejection. */
        loom506_finish(false);
        assert(!loom507_claim_open(true));
        get(LOOM506_FAILED, stale || !release_fail ? LOOM506_ACTION_FAILED : LOOM506_APPLIED);
        if (release_fail) {
            assert(report.quarantined && result.vm_retained && closes == 1);
            lua_close(s_resident_launcher.vm); /* Reclaim fake display fixture only. */
        } else assert(result.vm_closed && closes == 2);
    }
    assert(ota_reads == 1 && ota_accepts == 1 && !locked && !entered);
    assert(loom_diag_poll(&panel, &archive) == ESP_OK && archive.ticket == 1);
    printf("PASS 507 host %s\n", argv[1]);
}
