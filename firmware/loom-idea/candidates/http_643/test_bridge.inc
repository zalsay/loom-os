/* Drive the native HTTP handlers from Lua. Simulate independent scheduling by
 * running the foreground poll on the first HTTP wait, or skipping to deadline. */
#include "lua.h"
#include "lualib.h"
#include "lauxlib.h"
#define portMUX_TYPE int
#define portMUX_INITIALIZER_UNLOCKED 0
#define portENTER_CRITICAL(p) assert(!(*(p))++)
#define portEXIT_CRITICAL(p) assert((*(p))--==1)
#define httpd_uri_match_wildcard ((void *)&st)
#define h643_alloc(n) calloc(1,n)
static int64_t now;
static int64_t esp_timer_get_time(void) { return now; }
static unsigned esp_random(void) { return 2345678u; }
static void vTaskDelay(int ms);
#include "sta_static.c"
static lua_State *vm;
static bool l565_owner(lua_State *L) { return L==vm; }
#include "bridge.inc"
static const char *mode;
static uint32_t stale;
static void vTaskDelay(int ms) {
    assert(!mailbox);
    now+=ms*1000;
    if(!strcmp(mode,"timeout")) {
        h643_input input;
        if(h643_take(&input)) stale=input.ticket;
        return;
    }
    if(!strcmp(mode,"stop")) { h643_routes(false); return; }
    if(!strcmp(mode,"offline")) { h643_offline(); return; }
    if(stale) {
        h643_reply(stale,200,1,"OLD",3);
        stale=0;
    }
    lua_getglobal(vm,"poll");
    lua_call(vm,0,0);
}
static int request(lua_State *L) {
    bool post=lua_isstring(L,2);
    const char *body=luaL_optstring(L,2,"");
    httpd_req_t r={.uri=luaL_checkstring(L,1),.method=post?HTTP_POST:HTTP_GET,
        .body=body,.content_len=strlen(body),.content_type=luaL_optstring(L,3,NULL)};
    mode=luaL_optstring(L,4,"");
    status=0; sent=NULL; sent_len=0; sandboxed=false; mime=NULL;
    regs[post?4:3].handler(&r);
    assert(status && sent && sandboxed && mime && !pending && !mailbox);
    lua_pushinteger(L,status);
    lua_pushlstring(L,sent,sent_len);
    lua_pushstring(L,mime);
    if(!strcmp(mode,"offline")) {
        assert(!atomic_load(&ready));
        assert(loom_config_static_sta_ready(&st)==ESP_OK);
    }
    return 3;
}
static void check_apps(void) {
    assert(regs[3].method==HTTP_GET && regs[4].method==HTTP_POST);
    assert(loom_config_static_sta_ready(&st)==ESP_OK && starts==1);
    ip++;
    assert(loom_config_static_sta_ready(&st)==ESP_OK && starts==2 && stops==1 && count==5);
    vm=luaL_newstate();
    luaL_openlibs(vm);
    lua_register(vm,"http_routes",h643_lua_routes);
    lua_register(vm,"http_take",h643_lua_take);
    lua_register(vm,"http_reply",h643_lua_reply);
    lua_register(vm,"request",request);
    if(luaL_dofile(vm,"test.lua")) { fprintf(stderr,"Lua: %s\n",lua_tostring(vm,-1)); abort(); }
    lua_close(vm);
    assert(!serving && !pending && h643_code()==12345678);
    httpd_req_t get={.uri="/loom/config",.method=HTTP_GET};
    status=200;
    assert(regs[0].handler(&get)==ESP_OK && status==200 && sent_len==sizeof loom_public_config_page);
    puts("PASS persistent config after App shutdown, same lease, IP rebind and recovery");
}
