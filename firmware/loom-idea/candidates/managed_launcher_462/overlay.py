"""Extend only the frozen 442 native Launcher event loop and guards."""


def edit(src, old, new):
    if src.count(old) != 1:
        raise ValueError(f"462 anchor drift: {old[:86]!r}")
    return src.replace(old, new, 1)


def events(src):
    src = edit(src, '#include "event_witness.h"\n',
               '#include "event_witness.h"\n#include "startup_check.h"\n')
    src = edit(src, '        if (status != LUA_OK) {\n            const char *msg',
               '        if (status != LUA_OK) {\n            loom462_poll_error(L);\n            const char *msg')
    src = edit(src, "static int lua_lvgl_process_events(lua_State *L)", """static void loom462_poll_returned(lua_State *L)
{
    if (lua_lvgl_lock() != ESP_OK) return;
    bool observed = false;
    lv_obj_t *root = s_lvgl.root_screen;
    lv_display_t *display = s_lvgl.display;
    if (s_lvgl.runtime_owner == L && s_lvgl.runtime_initialized && root && display &&
            !cap_lua_runtime_stop_requested(L) && lv_display_get_screen_active(display) == root) {
        observed = loom462_service_poll(L, s_lvgl.display_session, display, root);
    }
    lua_lvgl_unlock();
    if (observed) ESP_LOGI(TAG, "launcher_startup_selftest_observed; not OTA acceptance");
}

static int lua_lvgl_process_events(lua_State *L)""")
    return edit(src, '    count = lua_lvgl_drain_events_for(L, timeout_ms);\n',
                '    count = lua_lvgl_drain_events_for(L, timeout_ms);\n'
                '    if (timeout_ms > 0) loom462_poll_returned(L);\n')


def service(src):
    return edit(src, '#include "callback_guard.inc"\n',
                '#include "callback_guard.inc"\n#include "service_poll.inc"\n')


def wiring(src):
    src = edit(src, '#include "callback_guard.h"\n',
               '#include "callback_guard.h"\n#include "startup_check.h"\n')
    return edit(src, "void loom432_lease_end(", """/* Only the current ROM worker can observe or reject its startup poll. */
static loom462_startup_t startup_check;

bool loom462_owner_poll(loom418_owner_t owner, const void *task, uint64_t now_ms)
{
    portENTER_CRITICAL(&owner_lock);
    const bool observed = task && task == worker && owner.vm == loaded_vm &&
                          loom462_sample(&startup_check, &trial, owner, now_ms);
    portEXIT_CRITICAL(&owner_lock);
    return observed;
}

/* Failure can be recorded even when the display guards are contended. */
void loom462_poll_error(const void *vm)
{
    const TaskHandle_t task = xTaskGetCurrentTaskHandle();
    portENTER_CRITICAL(&owner_lock);
    if (task && task == worker && vm && vm == loaded_vm)
        loom462_reject(&startup_check);
    portEXIT_CRITICAL(&owner_lock);
}

void loom432_lease_end(""")
