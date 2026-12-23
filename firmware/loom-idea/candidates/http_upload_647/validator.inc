#include "upload.h"

static int upload647_call(lua_State *L) {
    upload647 *req = lua_touserdata(L, 2);
    lua_pushvalue(L, 1);
    lua_pushlstring(L, req->raw, req->size);
    lua_call(L, 1, 1);
    return 1;
}

static int upload647_poll(lua_State *L) {
    if (!l565_owner(L) || !lua_isfunction(L, 1)) return 0;
    upload647 *req = upload647_take();
    if (!req) return 0;
    /* Include the string allocation inside pcall so errors release the borrow. */
    lua_pushcfunction(L, upload647_call);
    lua_pushvalue(L, 1);
    lua_pushlightuserdata(L, req);
    int result = 503;
    if (lua_pcall(L, 2, 1, 0) == LUA_OK) {
        result = 422;
        if (lua_type(L, -1) == LUA_TSTRING) {
            size_t n;
            const char *id = lua_tolstring(L, -1, &n);
            if (n && n < sizeof req->id && !memchr(id, 0, n)) {
                memcpy(req->id, id, n);
                req->id[n] = 0;
                result = 200;
            }
        } else if (lua_isinteger(L, -1) && lua_tointeger(L, -1) == 409) result = 409;
    }
    lua_pop(L, 1);
    upload647_finish(req, result);
    return 0;
}
