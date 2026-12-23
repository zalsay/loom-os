/* Compiled inside the display platform TU. Independent of cap_lua's job
 * finalizer: no other task can destroy this VM on script return. */
#include "loom_launcher_runner.h"
#include "loom_borrow_lvgl.h"
#include "lauxlib.h"
#include "lualib.h"
#include <stdatomic.h>
#include <string.h>

#include "loom_launcher_entry_499.inc"

static atomic_flag s_manual_attempt = ATOMIC_FLAG_INIT;
static struct {
    lua_State *vm;
    uint64_t job;
    int64_t last_us, deadline_us;
    display_service_session_handle_t display;
    bool returned;
    int outcome;
} s_manual_launcher;

static bool launcher_active(void)
{
    const int64_t now = esp_timer_get_time();
    if (now < s_manual_launcher.last_us || now >= s_manual_launcher.deadline_us)
        return false;
    s_manual_launcher.last_us = now;
    return true;
}

static int lua_launcher_active(lua_State *vm)
{
    lua_pushboolean(vm, vm == s_manual_launcher.vm && launcher_active());
    return 1;
}

static int lua_touch_available(lua_State *vm)
{
    display_service_info_t info = {0};
    const bool available = display_service_session_get_info(s_manual_launcher.display, &info)
                                == ESP_OK && info.touch_available;
    lua_pushboolean(vm, available);
    return 1;
}

static int lua_touch_registered(lua_State *vm)
{
    bool registered = false;
    const bool confirmed = display_service_lvgl_touch_registered(&registered) == ESP_OK && registered;
    lua_pushboolean(vm, confirmed);
    return 1;
}

static int lua_launcher_touch(lua_State *vm)
{
    static const luaL_Reg methods[] = {
        {"is_available", lua_touch_available}, {"is_registered", lua_touch_registered}, {NULL, NULL}
    };
    luaL_newlib(vm, methods);
    return 1;
}

static int lua_launcher_system_search(lua_State *vm)
{
    static const struct { const char *name, *path; } assets[] = {
        {"core.errors", "/system/core/errors.lua"},
        {"core.ui_runtime", "/system/core/ui_runtime.lua"},
        {"core.navigation", "/system/core/navigation.lua"},
        {"api.nav", "/system/api/nav.lua"},
        {"ui.launcher", "/system/ui/launcher.lua"},
    };
    size_t length;
    const char *name = luaL_checklstring(vm, 1, &length);
    for (size_t i = 0; i < sizeof(assets) / sizeof(assets[0]); ++i) {
        if (strlen(assets[i].name) != length || memcmp(assets[i].name, name, length))
            continue;
        const char *path = assets[i].path;
        loom_system_view_t view;
        if (loom_system_read(path, strlen(path), &view) != LOOM_SYSTEM_OK)
            return luaL_error(vm, "fixed Launcher asset unavailable: %s", path);
        if (luaL_loadbufferx(vm, (const char *)view.data, view.size, path, "t") != LUA_OK)
            return lua_error(vm);
        return 1;
    }
    lua_pushliteral(vm, "\n\tmodule not in fixed Launcher package");
    return 1;
}

static void lua_launcher_base(lua_State *vm)
{
    luaL_requiref(vm, LUA_GNAME, luaopen_base, 1);
    lua_pop(vm, 1);
    luaL_requiref(vm, LUA_TABLIBNAME, luaopen_table, 1);
    lua_pop(vm, 1);
    luaL_requiref(vm, LUA_STRLIBNAME, luaopen_string, 1);
    lua_pop(vm, 1);
    lua_pushnil(vm);
    lua_setglobal(vm, "dofile");
    lua_pushnil(vm);
    lua_setglobal(vm, "loadfile");
    luaL_requiref(vm, LUA_LOADLIBNAME, luaopen_package, 1);
    lua_newtable(vm);
    lua_pushcfunction(vm, lua_launcher_system_search);
    lua_rawseti(vm, -2, 1);
    lua_setfield(vm, -2, "searchers");
    lua_pushnil(vm);
    lua_setfield(vm, -2, "loadlib");
    lua_pop(vm, 1);
}

/* Protected as a whole, including library setup and loading the entry.
 * Script text cannot supply the job, VM identity, or cleanup acknowledgement. */
static int lua_launcher_execute(lua_State *vm)
{
    lua_launcher_base(vm);
    luaL_requiref(vm, "lvgl", loom_borrow_lvgl_open, 0);
    lua_pop(vm, 1);
    luaL_requiref(vm, "loom_touch", lua_launcher_touch, 0);
    lua_pop(vm, 1);

    if (luaL_loadbufferx(vm, (const char *)loom_launcher_entry_499,
            sizeof(loom_launcher_entry_499), "@loom_idea/launcher.lua", "t") != LUA_OK)
        return lua_error(vm);
    lua_call(vm, 0, 1);
    lua_getfield(vm, -1, "run");
    lua_newtable(vm);
    lua_pushcfunction(vm, lua_launcher_active);
    lua_setfield(vm, -2, "active");
    lua_pushboolean(vm, 1);
    lua_setfield(vm, -2, "native_cleanup");
    lua_call(vm, 1, 1);

    if (lua_istable(vm, -1)) {
        lua_pushliteral(vm, "reason");
        lua_rawget(vm, -2);
        const char *reason = lua_type(vm, -1) == LUA_TSTRING ? lua_tostring(vm, -1) : NULL;
        lua_pushliteral(vm, "ui");
        lua_rawget(vm, -3);
        const char *ui = lua_type(vm, -1) == LUA_TSTRING ? lua_tostring(vm, -1) : NULL;
        if (reason && !strcmp(reason, "owner_stopped"))
            s_manual_launcher.outcome = LOOM_LAUNCHER_STOPPED;
        else if (reason && !strcmp(reason, "user_exit") && ui && !strcmp(ui, "native_cleanup_pending"))
            s_manual_launcher.outcome = LOOM_LAUNCHER_USER_EXIT;
    }
    return 0;
}

static esp_err_t launcher_native_release(loom_launcher_key_t key,
    display_service_session_handle_t session, lv_obj_t *parking, void *ctx)
{
    if (ctx != &s_manual_launcher || !s_manual_launcher.returned ||
            key.job != s_manual_launcher.job || key.vm != s_manual_launcher.vm ||
            session != s_manual_launcher.display)
        return ESP_ERR_INVALID_STATE;
    return loom_borrow_lvgl_release_locked(s_manual_launcher.vm, session, parking);
}

int loom_launcher_run_once(uint64_t job, uint32_t ui_ms, uint32_t home_ms,
                           loom_launcher_run_t *out)
{
    if (!out) return LOOM_INVALID;
    *out = (loom_launcher_run_t){.result = LOOM_INVALID};
    if (!job || !ui_ms || ui_ms > 80000 || !home_ms || home_ms > 8000)
        return LOOM_INVALID;
    const int64_t now = esp_timer_get_time(), span = (int64_t)ui_ms * 1000;
    if (now < 0 || now > INT64_MAX - span) return out->result = LOOM_FAILED;
    if (atomic_flag_test_and_set(&s_manual_attempt)) return out->result = LOOM_DUPLICATE;
    lua_State *vm = luaL_newstate();
    if (!vm) {
        atomic_flag_clear(&s_manual_attempt);
        return out->result = LOOM_FAILED;
    }
    const loom_launcher_key_t key = {job, vm};
    int result = loom_display_launcher_begin(key, launcher_native_release, &s_manual_launcher,
                                             &s_manual_launcher.display);
    if (result != LOOM_OK) {
        lua_close(vm); /* No display binding or Launcher bytecode was entered. */
        atomic_flag_clear(&s_manual_attempt);
        out->vm_closed = true;
        return out->result = result;
    }

    s_manual_launcher.vm = vm;
    s_manual_launcher.job = job;
    s_manual_launcher.last_us = now;
    s_manual_launcher.deadline_us = now + span;
    s_manual_launcher.outcome = LOOM_LAUNCHER_SCRIPT_FAILED;
    esp_err_t bind = loom_borrow_lvgl_bind(vm, s_manual_launcher.display);
    out->lua_status = LUA_ERRRUN;
    if (bind == ESP_OK) {
        lua_pushcfunction(vm, lua_launcher_execute);
        out->lua_status = lua_pcall(vm, 0, 0, 0);
    }
    s_manual_launcher.returned = true;
    out->outcome = s_manual_launcher.outcome;

    result = loom_display_launcher_finish(key, home_ms, &out->handoff);
    if (bind == ESP_OK && result == LOOM_OK && out->handoff.cleanup_called &&
            out->handoff.cleanup_complete && out->handoff.cleanup_error == ESP_OK &&
            loom_diag_has_receipt(&out->handoff.home)) {
        lua_close(vm);
        s_manual_launcher.vm = NULL;
        out->vm_closed = true;
    } else {
        out->vm_retained = true;
    }
    if (result != LOOM_OK) return out->result = result;
    if (!out->vm_closed || out->lua_status != LUA_OK) return out->result = LOOM_FAILED;
    if (out->outcome == LOOM_LAUNCHER_STOPPED) return out->result = LOOM_EXPIRED;
    return out->result = out->outcome == LOOM_LAUNCHER_USER_EXIT ? LOOM_OK : LOOM_FAILED;
}
