/* Exercise the generated run_once with real Lua; fake only its dependencies. */
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdatomic.h>
#include <string.h>
#include "esp_iris.h"
#include "lauxlib.h"
#include "lualib.h"
#include "loom_control.h"
#include "sdkconfig.h"
#include "loom_diag_contract.h"
typedef int portMUX_TYPE;
#define portMUX_INITIALIZER_UNLOCKED 0
#define portENTER_CRITICAL(p) do { assert(!*(p)); *(p)=1; } while (0)
#define portEXIT_CRITICAL(p) do { assert(*(p)); *(p)=0; } while (0)
#define ESP_LOGI(...) ((void)0)
#define ESP_LOGE(...) ((void)0)
static esp_iris_status_t iris = {.started=true,.session_ready=true,.session_id=1,
    .boot_id=UINT64_C(0xfedcba9876543210),.transport=ESP_IRIS_TRANSPORT_KIND_USB};
esp_err_t esp_iris_get_status(esp_iris_status_t *s) { *s=iris; return ESP_OK; }
static int64_t esp_timer_get_time(void) { return 42; }
enum { LOOM_IRIS_SERVICE=0x4c4f, LOOM_RPC_STATUS=1, LOOM_RPC_DIAGNOSTIC_STATUS=5 };
#include "loom_launcher_control.inc"
#include "loom_launcher_trace.inc"
#include "loom_trace_lua.inc"
typedef struct { uint64_t job; lua_State *vm; } loom_launcher_key_t;
typedef struct { bool cleanup_called, cleanup_complete; int cleanup_error; loom_diag_status_t home; } loom_launcher_exit_t;
#include "loom_launcher_runner.h"
static atomic_flag s_resident_attempt=ATOMIC_FLAG_INIT;
static struct { lua_State *vm; uint64_t job; void *display; bool admitted,returned; int outcome; } s_resident_launcher;
static int scenario;
static unsigned frames;
static lua_State *loom_launcher_new_vm(void) { return scenario==1 ? NULL : luaL_newstate(); }
static int launcher_native_release;
static int loom_display_launcher_begin(loom_launcher_key_t key,int cb,void *ctx,void **out)
{ return scenario==2 ? LOOM_BUSY : LOOM_OK; }
static int loom_borrow_lvgl_bind(lua_State *vm,void *d)
{ assert(boot_trace.stage==TRACE_BIND); return scenario==3 ? -17 : ESP_OK; }
static int lua_launcher_execute(lua_State *vm)
{
    assert(boot_trace.stage==TRACE_SETUP);
    luaL_openlibs(vm);
    const char *src = scenario==4 ? "\nerror('private text')" :
        scenario==5 ? "error({})" : scenario==7 ? "return function() error('loop') end" :
        scenario==8 ? "return function() return false end" : "return function() return 'user_exit' end";
    assert(!luaL_loadbuffer(vm,src,strlen(src),"/system/main.lua"));
    lua_call(vm,0,1);
    return 1;
}
static bool launcher_first_frame(lua_State *vm, bool installing)
{ assert(installing && boot_trace.stage==TRACE_FRAME); ++frames; return scenario!=6; }
static int loom_display_launcher_finish(loom_launcher_key_t k, uint32_t budget, loom_launcher_exit_t *h)
{
    h->cleanup_called=h->cleanup_complete=true;
    h->home=(loom_diag_status_t){.state=LOOM_DIAG_COMPLETE,.ticket=1,.generation=1};
    return scenario==9 ? LOOM_FAILED : LOOM_OK;
}
#include "run_once.inc"

int main(int argc, char **argv)
{
    assert(argc==2);
    scenario=atoi(argv[1]);
    if (scenario) {
        loom_launcher_run_t run;
        int result=loom_launcher_run_once(1,6000,&run);
        assert((result==LOOM_OK)==(scenario==10));
        assert(frames==(scenario>=6));
        if (run.vm_retained) lua_close(s_resident_launcher.vm);
        LOOM_TRACE(2, TRACE_VM, 0);
    }
    esp_iris_rpc_request_t r={.service_id=LOOM_IRIS_SERVICE,.method_id=5};
    size_t n=99;
    uint8_t buf[36],copy[36];
    loom_diag_status_t diag={.state=LOOM_DIAG_INITIALIZING};
    assert(!loom_trace_query(&r) && loom_diag_readout(&diag,NULL,0,buf,36)==16);
    uint8_t q=2;
    r.payload=&q; r.payload_size=1;
    assert(!loom_trace_query(&r) && loom_diag_readout(&diag,&q,1,buf,36)==24);
    q=3;
    r.payload_size=2;
    assert(loom_trace_rpc(&r,buf,36,&n,NULL)==ESP_ERR_INVALID_ARG && !n);
    r.payload_size=1;
    assert(loom_trace_rpc(&r,buf,35,&n,NULL)==ESP_ERR_INVALID_SIZE && !n);
    r.method_id=6;
    assert(loom_trace_rpc(&r,buf,36,&n,NULL)==ESP_ERR_INVALID_ARG && !n);
    r.method_id=5;
    iris.transport=ESP_IRIS_TRANSPORT_KIND_TCP;
    assert(loom_trace_rpc(&r,buf,36,&n,NULL)==ESP_ERR_INVALID_STATE && !n);
    iris.transport=ESP_IRIS_TRANSPORT_KIND_USB;
    assert(loom_trace_rpc(&r,buf,36,&n,NULL)==ESP_OK && n==36);
    assert(loom_trace_rpc(&r,copy,36,&n,NULL)==ESP_OK && !memcmp(buf,copy,36));
    assert(!loom506.ticket && !loom506.action);
    assert(fwrite(buf,1,n,stdout)==n);
}
