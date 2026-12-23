#include "ota.h"
static int ota668_lua(lua_State *L) {
    if (!l565_owner(L)) return 0;
    ota668_view v;
    ota668_snapshot(&v,(uint32_t)luaL_optinteger(L,1,0));
    lua_pushinteger(L,v.revision);
    lua_pushinteger(L,v.status);
    lua_pushinteger(L,(v.bytes+1023)/1024);
    lua_pushstring(L,v.source);
    lua_pushstring(L,v.id);
    return 5;
}
