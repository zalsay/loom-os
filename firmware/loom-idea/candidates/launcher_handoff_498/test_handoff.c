/* Real candidate ledgers/coordinator; owner, LVGL and presenter transport
 * have deterministic host fixtures. The target object check uses real headers. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "loom_launcher_handoff.h"

struct lv_display_t { lv_obj_t *active; };
struct lv_obj_t { lv_display_t *display; };

static lv_display_t panel;
static lv_display_t *def = &panel;
static lv_obj_t boot = {&panel}, lua_screen = {&panel}, home = {&panel}, label = {&panel};
static bool locked, fail_lock, lease_valid = true;
static unsigned loads, releases, exact_calls;
static int64_t ticks = 1000;
static const char *scenario;
enum { ESP_DISPLAY_PRESENT_CONTRACT_PARTITION, ESP_DISPLAY_PRESENT_FAULT_NONE, LV_ALIGN_TOP_LEFT };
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
static bool valid(void *ctx, uint32_t gen) { assert(!ctx); return lease_valid && gen == 7; }
static esp_lv_adapter_display_node_t node = {
    .lv_disp = &panel, .caps = {ESP_DISPLAY_PRESENT_CONTRACT_PARTITION, 480, 480},
    .cfg = {7, valid, NULL, &panel},
};
static esp_lv_adapter_display_node_t *lvgl_present_find_node(lv_display_t *d)
{ assert(locked); return d == &panel ? &node : NULL; }
static esp_err_t esp_display_presenter_get_fault_reason(void *p, int *fault)
{ assert(locked && p == &panel); *fault = ESP_DISPLAY_PRESENT_FAULT_NONE; return ESP_OK; }
static esp_err_t loom_diag_present_commit_exact(void *p, uint32_t ms, uint64_t *ticket)
{
    assert(locked && p == &panel && ms && ms <= 1000);
    ++exact_calls;
    *ticket = panel.active == &boot || !strcmp(scenario, "stale") ? 12 : 30;
    if (!strcmp(scenario, "late") && panel.active == &home) ticks += 20000;
    return ESP_OK;
}
static esp_err_t esp_lv_adapter_lock(int timeout)
{ (void)timeout; assert(!locked); if (fail_lock) return ESP_ERR_TIMEOUT; locked = true; return ESP_OK; }
static void esp_lv_adapter_unlock(void) { assert(locked); locked = false; }
static int64_t esp_timer_get_time(void) { return ticks; }
static lv_obj_t *lv_display_get_screen_active(lv_display_t *d) { assert(locked); return d->active; }
static lv_display_t *lv_obj_get_display(lv_obj_t *obj) { assert(locked); return obj->display; }
static lv_display_t *lv_display_get_default(void) { return def; }
static void lv_display_set_default(lv_display_t *d) { def = d; }
static lv_obj_t *lv_obj_create(lv_obj_t *parent) { assert(!parent && locked); return &home; }
static lv_obj_t *lv_label_create(lv_obj_t *screen) { assert(screen == &home); return &label; }
static void lv_obj_delete(lv_obj_t *obj) { assert(obj != panel.active); }
static int lv_color_hex(int x) { return x; }
static void lv_label_set_text(lv_obj_t *o, const char *s) { assert(o == &label && s); }
static void lv_obj_align(lv_obj_t *o, int a, int x, int y)
{ assert(o == &label && a == LV_ALIGN_TOP_LEFT && x && y); }
#define STYLE_STUB(name) static void lv_obj_set_style_##name(lv_obj_t *o, int x, int sel) \
{ assert(o && x && !sel); }
STYLE_STUB(bg_color)
STYLE_STUB(text_color)
STYLE_STUB(transform_scale_x)
STYLE_STUB(transform_scale_y)

#include "loom_diag_lvgl.inc"

static void frame(void)
{
    esp_err_t error = ESP_OK;
    loom_diag_begin(&node);
    lvgl_present_area_t area = {0, 0, 479,
        panel.active == &home && !strcmp(scenario, "partial") ? 478 : 479};
    loom_diag_region(&node, &area);
    (void)loom_diag_commit(&node, &error);
    loom_diag_cancel(&node, LOOM_PHASE_FRAME_RASTER, error);
}
static void vTaskDelay(int delay)
{
    assert(delay == 1);
    ticks += 1000;
    assert(esp_lv_adapter_lock(0) == ESP_OK);
    if (!strcmp(scenario, "wrong_generation")) lease_valid = false;
    if (!strcmp(scenario, "wrong_screen")) panel.active = &lua_screen;
    frame();
    esp_lv_adapter_unlock();
}
enum { LOOM_OK, LOOM_INVALID, LOOM_BUSY, LOOM_NOT_READY, LOOM_DUPLICATE,
       LOOM_EXPIRED, LOOM_FAILED, LOOM_OWNER_READY };
static struct { bool closed, quarantined; } report;
static struct { int state; } policy = {LOOM_OWNER_READY};
static display_service_session_handle_t session = &panel;
static bool acquired = true, foreign, entered;
static lv_obj_t *diagnostic_screen = &boot;
static int64_t last_us;
static int enter(bool bind)
{ assert(!bind); if (foreign) return LOOM_INVALID; if (entered) return LOOM_BUSY; entered = true; return LOOM_OK; }
static int leave(int r) { assert(entered); entered = false; return r; }
static int clock_ms(uint64_t *now) { last_us = ticks; *now = (uint64_t)ticks / 1000; return LOOM_OK; }
static int map_error(esp_err_t e)
{ return e == ESP_OK ? LOOM_OK : e == ESP_ERR_TIMEOUT ? LOOM_EXPIRED : LOOM_FAILED; }
static int checked(esp_err_t e) { return map_error(e); }
static esp_err_t display_service_session_lock(display_service_session_handle_t b)
{ assert(b == session); return esp_lv_adapter_lock(0); }
static void display_service_session_unlock(display_service_session_handle_t b)
{ assert(b == session); esp_lv_adapter_unlock(); }
static lv_display_t *display_service_session_display(display_service_session_handle_t b)
{ assert(b == session && locked); return &panel; }
static esp_err_t display_service_session_load_screen_locked(display_service_session_handle_t b, lv_obj_t *scr)
{ assert(b == session && locked && scr == &home); ++loads; panel.active = scr; return ESP_OK; }

#include "loom_launcher_handoff.inc"

static esp_err_t release(loom_launcher_key_t key, display_service_session_handle_t b,
                         lv_obj_t *parking, void *ctx)
{
    assert(locked && key.job == 21 && key.vm == &lua_screen &&
           b == session && parking == &boot && ctx == &label);
    ++releases;
    if (!strcmp(scenario, "blocked")) return ESP_ERR_TIMEOUT;
    if (strcmp(scenario, "no_park")) panel.active = parking;
    if (!strcmp(scenario, "late_cleanup")) ticks += 20000;
    return ESP_OK;
}

int main(int argc, char **argv)
{
    assert(argc == 2);
    scenario = argv[1];
    const loom_launcher_key_t key = {21, &lua_screen};
    loom_diag_status_t boot_receipt, archived;
    assert(esp_lv_adapter_lock(0) == ESP_OK);
    assert(loom_diag_arm_locked(&panel, &boot, ticks + 10000) == ESP_OK);
    panel.active = &boot;
    frame();
    esp_lv_adapter_unlock();
    assert(loom_diag_poll(&panel, &boot_receipt) == ESP_OK && boot_receipt.ticket == 12);
    display_service_session_handle_t borrowed;
    assert(loom_display_launcher_begin(key, release, &label, &borrowed) == LOOM_OK && borrowed == session);
    panel.active = &lua_screen;
    loom_launcher_exit_t out;
    assert(loom_display_launcher_finish((loom_launcher_key_t){20, key.vm}, 8, &out) == LOOM_NOT_READY);
    assert(loom_display_launcher_finish((loom_launcher_key_t){21, &label}, 8, &out) == LOOM_NOT_READY);
    foreign = true;
    assert(loom_display_launcher_finish(key, 8, &out) == LOOM_INVALID);
    foreign = false;
    assert(releases == 0 && loads == 0);
    fail_lock = !strcmp(scenario, "busy_lock");
    int result = loom_display_launcher_finish(key, 8, &out);
    fail_lock = false;
    if (!strcmp(scenario, "ok")) {
        assert(result == LOOM_OK && out.cleanup_complete && loom_diag_has_receipt(&out.home) &&
               out.home.ticket == 30 && out.home.generation == 7 && loads == 1 && exact_calls == 2);
    } else {
        assert(result != LOOM_OK && report.quarantined && !loom_diag_has_receipt(&out.home) && !out.home.ticket);
        if (!strcmp(scenario, "busy_lock")) assert(!out.cleanup_called && !releases && !loads);
        else if (!strcmp(scenario, "blocked"))
            assert(out.cleanup_called && !out.cleanup_complete && out.cleanup_error == ESP_ERR_TIMEOUT && !loads);
        else {
            assert(out.cleanup_complete && releases == 1);
            const bool deadline = !strcmp(scenario, "late") || !strcmp(scenario, "late_cleanup") ||
                                  !strcmp(scenario, "wrong_screen");
            const bool no_load = !strcmp(scenario, "no_park") || !strcmp(scenario, "late_cleanup");
            assert(result == (deadline ? LOOM_EXPIRED : LOOM_FAILED));
            assert(loads == (no_load ? 0u : 1u));
            assert(exact_calls == (!strcmp(scenario, "late") || !strcmp(scenario, "stale") ? 2u : 1u));
        }
    }
    assert(loom_diag_poll(&panel, &archived) == ESP_OK &&
           loom_diag_has_receipt(&archived) && archived.generation == boot_receipt.generation &&
           archived.ticket == boot_receipt.ticket);
    assert(loom_display_launcher_finish(key, 8, &out) == LOOM_DUPLICATE);
    assert(!locked && !entered);
    printf("PASS host %s\n", scenario);
}
