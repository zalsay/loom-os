#include "loom_launcher_control.h"

static bool loom506_lua_owner(lua_State *vm)
{
    return vm == s_resident_launcher.vm && !s_resident_launcher.returned;
}

static int loom506_lua_publish(lua_State *vm)
{
    const lua_Integer view = luaL_checkinteger(vm, 1);
    if (!loom506_lua_owner(vm) || view < LOOM506_LAUNCHER || view > LOOM506_CLOSING)
        return luaL_error(vm, "invalid Launcher view owner or value");
    if (s_resident_launcher.admitted) loom506_publish((enum loom506_view)view);
    return 0;
}

static int loom506_lua_take(lua_State *vm)
{
    if (!loom506_lua_owner(vm) || !s_resident_launcher.admitted)
        return luaL_error(vm, "Launcher not admitted");
    lua_pushinteger(vm, loom506_take());
    return 1;
}

static int loom506_lua_open(lua_State *vm)
{
    static const luaL_Reg methods[] = {
        {"take", loom506_lua_take}, {"publish", loom506_lua_publish}, {NULL, NULL}
    };
    luaL_newlib(vm, methods);
#define LOOM506_LUA_CONST(field) lua_pushinteger(vm, LOOM506_##field); lua_setfield(vm, -2, #field)
    LOOM506_LUA_CONST(LAUNCHER);
    LOOM506_LUA_CONST(DEMO);
    LOOM506_LUA_CONST(SETTINGS);
    LOOM506_LUA_CONST(CLOSING);
    LOOM506_LUA_CONST(OPEN_DEMO);
    LOOM506_LUA_CONST(BACK);
    LOOM506_LUA_CONST(EXIT);
#undef LOOM506_LUA_CONST
    return 1;
}
