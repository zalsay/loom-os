#include "event_witness.h"
#include "lua_lvgl_private.h"
#include "rom.h"

static loom418_proof_t proof;
static portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
static const char *const tag = "loom418";

bool loom418_trial_expected(void)
{
    portENTER_CRITICAL(&mux);
    const bool ok = loom418_expect(&proof);
    portEXIT_CRITICAL(&mux);
    return ok;
}

void loom418_trial_aborted(void)
{
    portENTER_CRITICAL(&mux);
    loom418_end(&proof, NULL, NULL, true);
    portEXIT_CRITICAL(&mux);
}

void loom418_file_loaded(lua_State *L, const char *path, const char *job_id)
{
    if (!path || strcmp(path, LOOM_ROM_ROOT LOOM_ROM_FILE) != 0 || !job_id || !job_id[0]) return;
    portENTER_CRITICAL(&mux);
    (void)loom418_load(&proof, L, true, true);
    portEXIT_CRITICAL(&mux);
}

void loom418_file_leaving(lua_State *L)
{
    portENTER_CRITICAL(&mux);
    loom418_end(&proof, L, NULL, false);
    portEXIT_CRITICAL(&mux);
}

void loom418_session_revoked(const void *session, bool closing)
{
    if (!session) return;
    portENTER_CRITICAL(&mux);
    loom418_end(&proof, NULL, session, closing);
    portEXIT_CRITICAL(&mux);
}

static loom418_owner_t live_locked(lua_State *L)
{
    loom418_owner_t o = {0};
    if (!L || s_lvgl.runtime_owner != L || !s_lvgl.runtime_initialized ||
            cap_lua_runtime_stop_requested(L)) return o;
    lv_obj_t *root = s_lvgl.root_screen;
    lv_display_t *display = s_lvgl.display;
    if (!root || !display || lv_display_get_screen_active(display) != root ||
            !loom418_live_lease(s_lvgl.display_session, display, &o.generation, &o.touch)) {
        return (loom418_owner_t){0};
    }
    o.vm = L;
    o.session = s_lvgl.display_session;
    o.root = root;
    o.display = display;
    return o;
}

void loom418_launcher_renderable(lua_State *L)
{
    if (lua_lvgl_lock() != ESP_OK) return;
    const loom418_owner_t o = live_locked(L);
    portENTER_CRITICAL(&mux);
    const bool bound = loom418_bind(&proof, o);
    portEXIT_CRITICAL(&mux);
    lua_lvgl_unlock();
    if (bound) ESP_LOGI(tag, "lua_job_loaded_and_running generation=%lu", (unsigned long)o.generation);
}

uint32_t loom418_latch_locked(void *event, const void *target)
{
    lv_event_t *e = event;
    if (lv_event_get_code(e) != LV_EVENT_CLICKED || !target || lv_event_get_target(e) != target) return 0;
    lv_indev_t *source = lv_indev_active();
    if (!source || lv_event_get_param(e) != source || lv_indev_get_type(source) != LV_INDEV_TYPE_POINTER)
        return 0;
    /* Do not read the Lua VM on this task. The script-task validates stop
     * before dispatch completion; this task only snapshots LVGL ownership. */
    loom418_owner_t o = {
        .vm = s_lvgl.runtime_owner, .session = s_lvgl.display_session,
        .display = s_lvgl.display, .root = s_lvgl.root_screen,
    };
    if (!o.vm || !o.root || !o.display || !o.session || !s_lvgl.runtime_initialized ||
            lv_display_get_screen_active(s_lvgl.display) != o.root ||
            !loom418_live_lease(o.session, o.display, &o.generation, &o.touch) || o.touch != source) return 0;
    bool owned_target = false;
    for (const lv_obj_t *obj = target; obj; obj = lv_obj_get_parent(obj)) {
        if (obj == o.root) {
            owned_target = true;
            break;
        }
    }
    portENTER_CRITICAL(&mux);
    const uint32_t result = loom418_enqueue(&proof, o, source, true, owned_target);
    portEXIT_CRITICAL(&mux);
    return result;
}

void loom418_callback_done(lua_State *L, uint32_t t, bool callback_ok)
{
    if (!t) return;
    loom418_owner_t o = {0};
    const bool locked = callback_ok && lua_lvgl_lock() == ESP_OK;
    if (locked) o = live_locked(L);
    portENTER_CRITICAL(&mux);
    const bool dispatched = loom418_dispatch(&proof, t, o, callback_ok && locked);
    portEXIT_CRITICAL(&mux);
    if (locked) lua_lvgl_unlock();
    if (dispatched) ESP_LOGI(tag, "touch_callback_returned generation=%lu ticket=%lu",
                             (unsigned long)o.generation, (unsigned long)t);
}
