#include "store.h"
static int store_copy(lua_State *L) {
    upload647 *body=lua_touserdata(L,1);
    lua_pushlstring(L,body->raw,body->size);
    return 1;
}
static int store_lua(lua_State *L) {
    if (!l565_owner(L)) return 0;
    store_view v={0};
    const char *base=luaL_optstring(L,1,NULL);
    if (base && !strcmp(base,"source")) {
        store_request(&v,NULL,NULL);
        lua_pushstring(L,v.base);
        lua_pushstring(L,v.ip);
        return 2;
    }
    store_request(&v,base,luaL_optstring(L,2,""));
    lua_pushinteger(L,v.status);
    lua_pushinteger(L,(v.bytes+1023)/1024);
    if (!v.body) return 2;
    lua_pushcfunction(L,store_copy);
    lua_pushlightuserdata(L,v.body);
    int result=lua_pcall(L,1,1,0);
    store_release(v.body);
    if (result!=LUA_OK) {
        lua_pushinteger(L,503);
        lua_pushinteger(L,0);
        return 2;
    }
    return 3;
}
