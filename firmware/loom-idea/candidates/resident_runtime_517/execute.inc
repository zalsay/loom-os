static int lua_launcher_execute(lua_State *vm)
{
    lua_launcher_base(vm);
    luaL_requiref(vm, LUA_UTF8LIBNAME, luaopen_utf8, 1);
    lua_pop(vm, 1);
    luaL_requiref(vm, LUA_COLIBNAME, luaopen_coroutine, 1);
    lua_pop(vm, 1);
    luaL_requiref(vm, "storage", luaopen_storage, 0);
    lua_pop(vm, 1);
    luaL_requiref(vm, "json", luaopen_json, 0);
    lua_pop(vm, 1);
    luaL_requiref(vm, "lvgl", loom_borrow_lvgl_open, 0);
    lua_pop(vm, 1);
    luaL_requiref(vm, "loom_touch", lua_launcher_touch, 0);
    lua_pop(vm, 1);

    /* Call the SYSTEM chunk with a boot context, not require's module name. */
    lua_pushcfunction(vm, lua_launcher_system_search);
    lua_pushliteral(vm, "main");
    lua_call(vm, 1, 1);
    if (!lua_isfunction(vm, -1))
        return luaL_error(vm, "SYSTEM main unavailable");
    lua_newtable(vm);
    luaL_requiref(vm, "loom_launcher_control", loom506_lua_open, 0);
    lua_setfield(vm, -2, "idea_owner");
    lua_call(vm, 1, 1);
    if (!lua_isfunction(vm, -1))
        return luaL_error(vm, "Runtime did not provide a resident loop");
    return 1;
}


