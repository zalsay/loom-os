#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include "esp_iris.h"
#include "lauxlib.h"
#include "lualib.h"
typedef int portMUX_TYPE;
#define portMUX_INITIALIZER_UNLOCKED 0
#define portENTER_CRITICAL(p) do { assert(*(p)==0); *(p)=1; } while(0)
#define portEXIT_CRITICAL(p) do { assert(*(p)==1); *(p)=0; } while(0)
static int64_t clock_us = 1000;
static int64_t esp_timer_get_time(void) { return clock_us; }
static esp_iris_status_t status = { .started=true,.session_ready=true,
    .transport=ESP_IRIS_TRANSPORT_KIND_USB,.boot_id=63,.session_id=19 };
esp_err_t esp_iris_get_status(esp_iris_status_t *out) { *out=status; return ESP_OK; }
enum { LOOM_IRIS_SERVICE=0x4c4f,LOOM_RPC_STATUS=1 };
#include "loom_launcher_control.inc"
static struct { lua_State *vm; bool returned, admitted; } s_resident_launcher;
#include "loom_launcher_control_lua.inc"

static unsigned outcome(void)
{
    const uint8_t query=1;
    const esp_iris_rpc_request_t req = { .service_id=LOOM_IRIS_SERVICE,.method_id=LOOM_RPC_STATUS,
        .payload=&query,.payload_size=1 };
    size_t n=0;
    uint8_t out[LOOM506_REPLY_BYTES];
    assert(loom506_rpc(&req,out,sizeof out,&n)==ESP_OK && n==sizeof out);
    return out[2];
}
static esp_err_t action(unsigned code,uint64_t boot,uint32_t revision)
{
    uint8_t in[LOOM506_QUERY_BYTES]={LOOM506_SCHEMA,code},out[LOOM506_REPLY_BYTES];
    loom506_write(in+4,boot,8);
    loom506_write(in+12,revision,4);
    const esp_iris_rpc_request_t req = { .service_id=LOOM_IRIS_SERVICE,.method_id=LOOM_RPC_STATUS,
        .payload=in,.payload_size=sizeof in };
    size_t n=0;
    return loom506_rpc(&req,out,sizeof out,&n);
}
static esp_err_t submit(void)
{ return action(LOOM560_OPEN_INSTALL,status.boot_id,loom506.revision); }

int main(void)
{
    loom506_publish(LOOM506_LAUNCHER);
    assert(submit()==ESP_ERR_INVALID_STATE && outcome()==LOOM506_NONE);
    assert(!loom560_arm_until);
    status.transport=ESP_IRIS_TRANSPORT_KIND_TCP;
    assert(!loom560_arm_install());
    assert(submit()==ESP_ERR_INVALID_STATE);
    status.transport=ESP_IRIS_TRANSPORT_KIND_USB;
    assert(loom560_arm_install());
    assert(action(9,status.boot_id,loom506.revision)==ESP_ERR_INVALID_ARG);
    assert(action(LOOM560_OPEN_INSTALL,status.boot_id+1,loom506.revision)==ESP_ERR_INVALID_STATE);
    assert(action(LOOM560_OPEN_INSTALL,status.boot_id,0)==ESP_ERR_INVALID_STATE);
    status.session_id++;
    assert(submit()==ESP_ERR_INVALID_STATE);
    assert(loom560_arm_install());
    clock_us+=45000000;
    assert(submit()==ESP_ERR_INVALID_STATE);
    assert(loom560_arm_install());
    loom506_publish(LOOM506_SETTINGS);
    loom506_publish(LOOM506_LAUNCHER);
    assert(submit()==ESP_ERR_INVALID_STATE);
    assert(loom560_arm_install());
    assert(submit()==ESP_OK && outcome()==LOOM506_QUEUED);
    assert(submit()==ESP_ERR_INVALID_STATE);
    loom560_disarm_install();
    assert(!loom506_take() && outcome()==LOOM506_VIEW_CHANGED);
    assert(loom560_arm_install());
    assert(submit()==ESP_OK);
    clock_us+=LOOM506_TTL_US;
    assert(!loom506_take() && outcome()==LOOM506_EXPIRED);
    assert(submit()==ESP_ERR_INVALID_STATE);
    assert(loom560_arm_install());
    assert(submit()==ESP_OK && loom506_take()==LOOM560_OPEN_INSTALL);
    loom560_finish_install(true);
    assert(outcome()==LOOM506_APPLIED && submit()==ESP_ERR_INVALID_STATE);
    assert(loom560_arm_install());
    assert(submit()==ESP_OK && loom506_take()==LOOM560_OPEN_INSTALL);
    loom560_finish_install(false);
    assert(outcome()==LOOM506_ACTION_FAILED);

    /* Native Lua arms only the admitted owner VM, not any other state. */
    lua_State *vm=luaL_newstate();
    assert(vm);
    luaL_openlibs(vm);
    luaL_requiref(vm,"control",loom506_lua_open,1);
    lua_pop(vm,1);
    assert(luaL_dostring(vm,"assert(control.OPEN_INSTALL==5); assert(not pcall(control.arm_install))")==LUA_OK);
    s_resident_launcher.vm=vm;
    assert(luaL_dostring(vm,"assert(not pcall(control.arm_install))")==LUA_OK);
    s_resident_launcher.admitted=true;
    assert(luaL_dostring(vm,"assert(control.arm_install()); control.disarm_install()")==LUA_OK);
    assert(submit()==ESP_ERR_INVALID_STATE);
    lua_close(vm);
    puts("PASS actual native overlay: unarmed, TCP, stale boot/revision, wrong session, expired, disarm, replay, owner-only Lua and one applied receipt");
}
