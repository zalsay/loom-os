#pragma once

#include "display_service.h"
#include "lua.h"

/* Private to the fixed Launcher VM on the resident display owner's task.
 * The stock cap_lua job API neither binds nor closes this borrowed runtime. */
esp_err_t loom_borrow_lvgl_bind(lua_State *vm, display_service_session_handle_t session);
int loom_borrow_lvgl_open(lua_State *vm);

/* Called after lua_pcall returns, holding the resident session's LVGL lock.
 * May acquire only the Lua-data mutex, in that order. Never closes session. */
esp_err_t loom_borrow_lvgl_release_locked(lua_State *vm,
    display_service_session_handle_t session, lv_obj_t *parking);
