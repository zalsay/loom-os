#include "bridge.h"

static int h643_lua_routes(lua_State *vm) {
    if(!l565_owner(vm)) return luaL_error(vm,"Inactive launcher");
    h643_routes(lua_toboolean(vm,1));
    return 0;
}

static int h643_lua_take(lua_State *vm) {
    if(!l565_owner(vm)) return 0;
    h643_input in;
    if(!h643_take(&in)) return 0;
    char *query=strchr(in.uri,'?');
    if(query) *query++=0;
    lua_pushinteger(vm,in.ticket);
    lua_pushstring(vm,in.post?"POST":"GET");
    lua_pushstring(vm,in.uri);
    lua_pushstring(vm,query?query:"");
    lua_pushlstring(vm,in.body,in.bytes);
    return 5;
}

static int h643_lua_reply(lua_State *vm) {
    if(!l565_owner(vm)) return 0;
    size_t len;
    const char *body=luaL_checklstring(vm,4,&len);
    h643_reply((uint32_t)luaL_checkinteger(vm,1),(int)luaL_checkinteger(vm,2),
               (int)luaL_checkinteger(vm,3),body,len);
    return 0;
}
