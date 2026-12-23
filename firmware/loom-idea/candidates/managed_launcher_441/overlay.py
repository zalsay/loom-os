"""Narrow overlays for completion only; the 438 presenter is unchanged."""


def edit(src, old, new):
    if src.count(old) != 1:
        raise ValueError(f"441 anchor drift: {old[:72]!r}")
    return src.replace(old, new, 1)


def event(src):
    start = "static loom418_owner_t live_locked(lua_State *L)"
    end = "void loom418_launcher_renderable(lua_State *L)"
    if src.count(start) != 1 or src.count(end) != 1 or src.index(start) >= src.index(end):
        raise ValueError("441 lease snapshot anchor")
    src = '#include "callback_guard.h"\n' + src[:src.index(start)] + src[src.index(end):]
    return edit(src, """    loom418_owner_t o = {0};
    const bool locked = callback_ok && lua_lvgl_lock() == ESP_OK;
    if (locked) o = live_locked(L);
    const bool dispatched = loom432_callback(o, t, callback_ok && locked);
    if (locked) lua_lvgl_unlock();
    if (dispatched) ESP_LOGI(tag, "touch_callback_returned generation=%lu ticket=%lu",
                             (unsigned long)o.generation, (unsigned long)t);""", """    uint32_t generation = 0;
    const bool locked = callback_ok && lua_lvgl_lock() == ESP_OK;
    bool dispatched = false;
    if (locked && L && s_lvgl.runtime_owner == L && s_lvgl.runtime_initialized &&
            !cap_lua_runtime_stop_requested(L)) {
        lv_obj_t *root = s_lvgl.root_screen;
        lv_display_t *display = s_lvgl.display;
        if (root && display && lv_display_get_screen_active(display) == root)
            dispatched = loom441_service_complete(L, s_lvgl.display_session, display, root, t, &generation);
    }
    if (!dispatched) {
        /* Empty owner can never furnish proof. Preserve the existing worker
         * rule for a successful Lua return, and consume a failed ticket. */
        (void)loom432_callback((loom418_owner_t){0}, t, callback_ok && locked);
    }
    if (locked) lua_lvgl_unlock();
    if (dispatched) ESP_LOGI(tag, "touch_callback_returned generation=%lu ticket=%lu",
                             (unsigned long)generation, (unsigned long)t);""")


def service(src):
    return edit(src, '#include "service_guard.inc"\n',
                '#include "service_guard.inc"\n#include "callback_guard.inc"\n')


def wiring(src):
    src = edit(src, '#include "wiring.h"\n', '#include "callback_guard.h"\n')
    return edit(src, """bool loom432_callback(loom418_owner_t owner, uint32_t ticket, bool success)
{
    TaskHandle_t self = xTaskGetCurrentTaskHandle();
    portENTER_CRITICAL(&owner_lock);
    const bool dispatched = (self == worker || !success) &&""", """bool loom432_callback(loom418_owner_t owner, uint32_t ticket, bool success)
{
    return loom441_owner_complete(owner, ticket, success, xTaskGetCurrentTaskHandle());
}

bool loom441_owner_complete(loom418_owner_t owner, uint32_t ticket, bool success, const void *task)
{
    portENTER_CRITICAL(&owner_lock);
    const bool dispatched = ((task && task == worker) || !success) &&""")
