/* Install only into the resident system.agent.runtime. App access continues
 * through api.agent's permission check and guarded resource cancellation. */
static int a627_lua_error(lua_State *vm,const char *code,const char *message) {
    lua_pushnil(vm);
    lua_createtable(vm,0,2);
    lua_pushstring(vm,code); lua_setfield(vm,-2,"code");
    lua_pushstring(vm,message); lua_setfield(vm,-2,"message");
    return 2;
}
static int a627_lua_drop(lua_State *vm) {
    a627_job **handle=luaL_checkudata(vm,1,"loom.agent.request");
    a627_detach(handle);
    return 0;
}
static int a627_lua_start(lua_State *vm) {
    if(!l565_owner(vm) || !lua_istable(vm,1))
        return a627_lua_error(vm,"E_INVALID_ARG","Invalid Agent request");
    lua_getfield(vm,1,"prompt");
    size_t n=0;
    const char *text=lua_type(vm,-1)==LUA_TSTRING?lua_tolstring(vm,-1,&n):NULL;
    if(!text || !n || n>512 || memchr(text,0,n))
        return a627_lua_error(vm,"E_INVALID_ARG","Expected 1 to 512 bytes of text");
    a627_job **handle=lua_newuserdatauv(vm,sizeof *handle,0);
    *handle=NULL;
    luaL_setmetatable(vm,"loom.agent.request");
    *handle=a627_submit(text,false,false);
    if(!*handle) return a627_lua_error(vm,"E_BUSY","Agent busy");
    return 1;
}
static int a627_lua_poll(lua_State *vm) {
    a627_job **handle=luaL_checkudata(vm,1,"loom.agent.request");
    a627_job *j=*handle;
    if(!l565_owner(vm) || !j) {
        a627_detach(handle);
        lua_pushboolean(vm,true);
        return 1+a627_lua_error(vm,"E_CANCELLED","Agent request closed");
    }
    bool done=atomic_load(&j->done);
    lua_pushboolean(vm,done);
    if(!done) return 1;
    int count=2;
    if(j->error) count=1+a627_lua_error(vm,"E_IO",j->error);
    else lua_pushstring(vm,j->reply);
    a627_detach(handle);
    return count;
}
static void a627_install(lua_State *vm) {
    static const luaL_Reg methods[]={{"start",a627_lua_start},{"poll",a627_lua_poll},
                                     {"cancel",a627_lua_drop},{NULL,NULL}};
    luaL_newmetatable(vm,"loom.agent.request");
    lua_pushcfunction(vm,a627_lua_drop);
    lua_setfield(vm,-2,"__gc");
    lua_pop(vm,1);
    lua_getglobal(vm,"require");
    lua_pushliteral(vm,"system.agent.runtime");
    lua_call(vm,1,1);
    lua_getfield(vm,-1,"set_adapter");
    luaL_newlib(vm,methods);
    lua_call(vm,1,1);
    if(!lua_toboolean(vm,-1)) luaL_error(vm,"Agent adapter rejected");
    lua_pop(vm,2);
}
