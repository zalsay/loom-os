#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

#include "esp_iris.h"
#include "lauxlib.h"
#include "lualib.h"

typedef int portMUX_TYPE;
#define portMUX_INITIALIZER_UNLOCKED 0
#define portENTER_CRITICAL(lock) do { assert(*(lock) == 0); *(lock) = 1; } while (0)
#define portEXIT_CRITICAL(lock) do { assert(*(lock) == 1); *(lock) = 0; } while (0)

static int64_t clock_us = 1000;
static esp_iris_status_t status = {
    .started = true, .session_ready = true, .transport = ESP_IRIS_TRANSPORT_KIND_USB,
    .boot_id = UINT64_C(0x123456789a), .session_id = 19,
};
static int64_t esp_timer_get_time(void) { return clock_us; }
esp_err_t esp_iris_get_status(esp_iris_status_t *out) { *out = status; return ESP_OK; }
enum { LOOM_IRIS_SERVICE = 0x4c4f, LOOM_RPC_STATUS = 1 };

#include "loom_launcher_control.inc"
static struct { lua_State *vm; bool returned, admitted; } s_resident_launcher;
#include "loom_launcher_control_lua.inc"

static uint8_t reply[LOOM506_REPLY_BYTES];
static size_t size;
static esp_err_t call(const uint8_t *payload, size_t n)
{
    const esp_iris_rpc_request_t request = {
        .service_id = LOOM_IRIS_SERVICE, .method_id = LOOM_RPC_STATUS, .payload = payload, .payload_size = n,
    };
    return loom506_rpc(&request, reply, sizeof(reply), &size);
}

static void get(unsigned view, unsigned outcome)
{
    const uint8_t query = 1;
    assert(call(&query, 1) == ESP_OK && size == sizeof(reply));
    assert(reply[0] == 1 && reply[1] == view && reply[2] == outcome);
    assert(loom506_read(reply + 4, 8) == status.boot_id && !loom506_read(reply + 20, 4));
}

static void payload(uint8_t *p, unsigned action)
{
    memset(p, 0, LOOM506_QUERY_BYTES);
    p[0] = 1;
    p[1] = action;
    memcpy(p + 4, reply + 4, 12);
}

static void submit(unsigned action)
{
    uint8_t p[LOOM506_QUERY_BYTES];
    payload(p, action);
    assert(call(p, sizeof(p)) == ESP_OK && reply[2] == LOOM506_QUEUED);
    assert(call(p, sizeof(p)) == ESP_ERR_INVALID_STATE && size == 0);
}

static int pump(lua_State *vm)
{
    static const uint8_t from[] = {LOOM506_LAUNCHER, LOOM506_DEMO, LOOM506_LAUNCHER};
    static const uint8_t action[] = {LOOM506_OPEN_DEMO, LOOM506_BACK, LOOM506_EXIT};
    static unsigned step;
    assert(vm == s_resident_launcher.vm && step < 3);
    get(from[step], step ? LOOM506_APPLIED : LOOM506_NONE);
    submit(action[step++]);
    lua_pushboolean(vm, true);
    return 1;
}

static void lua_ok(lua_State *vm, int err)
{
    if (err != LUA_OK) fprintf(stderr, "%s\n", lua_tostring(vm, -1));
    assert(err == LUA_OK);
}

int main(int argc, char **argv)
{
    assert(argc == 4);
    uint8_t p[LOOM506_QUERY_BYTES];
    get(LOOM506_OFF, LOOM506_NONE);
    payload(p, LOOM506_OPEN_DEMO);
    assert(call(p, sizeof(p)) == ESP_ERR_INVALID_STATE);
    loom506_publish(LOOM506_LAUNCHER);
    get(LOOM506_LAUNCHER, LOOM506_NONE);
    payload(p, LOOM506_OPEN_DEMO);
    assert(call(p, sizeof(p) - 1) == ESP_ERR_INVALID_SIZE);
    p[2] = 1;
    assert(call(p, sizeof(p)) == ESP_ERR_INVALID_ARG);
    p[2] = 0; p[4] ^= 1;
    assert(call(p, sizeof(p)) == ESP_ERR_INVALID_STATE);
    payload(p, LOOM506_BACK);
    assert(call(p, sizeof(p)) == ESP_ERR_INVALID_STATE);
    status.transport = ESP_IRIS_TRANSPORT_KIND_TCP;
    const uint8_t query = 1;
    assert(call(&query, 1) == ESP_ERR_INVALID_STATE);
    status.transport = ESP_IRIS_TRANSPORT_KIND_USB;
    puts("PASS USB-only admission, boot binding, exact payload and expected view");

    get(LOOM506_LAUNCHER, LOOM506_NONE);
    payload(p, LOOM506_OPEN_DEMO);
    submit(LOOM506_OPEN_DEMO);
    clock_us += LOOM506_TTL_US;
    assert(!loom506_take());
    get(LOOM506_LAUNCHER, LOOM506_EXPIRED);
    assert(call(p, sizeof(p)) == ESP_ERR_INVALID_STATE);
    submit(LOOM506_OPEN_DEMO);
    status.session_id++;
    assert(!loom506_take());
    get(LOOM506_LAUNCHER, LOOM506_EXPIRED);
    submit(LOOM506_OPEN_DEMO);
    loom506_publish(LOOM506_SETTINGS);
    loom506_publish(LOOM506_LAUNCHER);
    assert(!loom506_take());
    get(LOOM506_LAUNCHER, LOOM506_VIEW_CHANGED);
    submit(LOOM506_EXIT);
    assert(loom506_take() == LOOM506_EXIT && !loom506_take());
    loom506_publish(LOOM506_CLOSING);
    get(LOOM506_CLOSING, LOOM506_RUNNING);
    loom506_finish(false);
    get(LOOM506_FAILED, LOOM506_ACTION_FAILED);
    puts("PASS no replay, deadline, disconnect, local navigation and failed home handoff");

    memset(&loom506, 0, sizeof(loom506));
    lua_State *vm = luaL_newstate();
    assert(vm);
    s_resident_launcher.vm = vm;
    luaL_openlibs(vm);
    lua_getglobal(vm, "package");
    lua_pushfstring(vm, "%s/?.lua", argv[3]);
    lua_setfield(vm, -2, "path");
    lua_pop(vm, 1);
    luaL_requiref(vm, "loom_launcher_control", loom506_lua_open, 0);
    lua_pop(vm, 1);
    lua_pushcfunction(vm, pump);
    lua_setglobal(vm, "native_pump");
    lua_ok(vm, luaL_dofile(vm, argv[1]));
    lua_ok(vm, luaL_dofile(vm, argv[2]));
    lua_getfield(vm, -1, "begin");
    lua_ok(vm, lua_pcall(vm, 0, 1, 0));
    get(LOOM506_OFF, LOOM506_NONE);
    s_resident_launcher.admitted = true;
    loom506_publish(LOOM506_LAUNCHER);
    lua_ok(vm, lua_pcall(vm, 0, 1, 0));
    assert(lua_type(vm, -1) == LUA_TSTRING && !strcmp(lua_tostring(vm, -1), "user_exit"));
    get(LOOM506_CLOSING, LOOM506_RUNNING);
    s_resident_launcher.returned = true;
    loom506_finish(true);
    get(LOOM506_IDEA_HOME, LOOM506_APPLIED);
    assert(loom506_read(reply + 16, 4) == 3);
    lua_ok(vm, luaL_dostring(vm, "assert_view_sequence()"));
    lua_close(vm);
    puts("PASS actual native RPC → Lua navigation → Demo, Launcher, confirmed IDEA Home");
}
