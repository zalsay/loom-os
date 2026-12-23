#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "lauxlib.h"
#include "lualib.h"
#include "esp_iris.h"
#include "loom_system_assets.h"

typedef int portMUX_TYPE;
#define portMUX_INITIALIZER_UNLOCKED 0
#define portENTER_CRITICAL(l) do { assert(!*(l)); *(l) = 1; } while (0)
#define portEXIT_CRITICAL(l) do { assert(*(l)); *(l) = 0; } while (0)
enum { LOOM_IRIS_SERVICE = 0x4c4f, LOOM_RPC_STATUS = 1 };
static int64_t esp_timer_get_time(void) { return 1000; }
static esp_iris_status_t iris = {
    .started = true, .session_ready = true, .transport = ESP_IRIS_TRANSPORT_KIND_USB,
    .boot_id = UINT64_C(0x123456789a), .session_id = 19,
};
esp_err_t esp_iris_get_status(esp_iris_status_t *out) { *out = iris; return ESP_OK; }
#include "loom_launcher_control.inc"

static struct { lua_State *vm; bool returned, admitted; } s_resident_launcher;
#include "loom_launcher_entry_499.inc"
#include "loom_launcher_control_lua.inc"
#include "host_assets.inc"

static bool fail_scheduler, local_touch;
static unsigned load_count, step;
loom_system_result_t loom_system_read(const char *p, size_t len, loom_system_view_t *out)
{
    if (!strcmp(p, "/system/core/timers.lua")) {
        ++load_count;
        if (fail_scheduler) return LOOM_SYSTEM_NOT_FOUND;
    }
    for (unsigned i = 0; i < sizeof(host_assets) / sizeof(host_assets[0]); ++i)
        if (strlen(host_assets[i].path) == len && !memcmp(host_assets[i].path, p, len)) {
            *out = (loom_system_view_t){host_assets[i].data, host_assets[i].size};
            return LOOM_SYSTEM_OK;
        }
    return LOOM_SYSTEM_NOT_FOUND;
}

#include "runner_extract.inc"

static uint8_t reply[LOOM506_REPLY_BYTES];
static void rpc(const uint8_t *payload, size_t size)
{
    esp_iris_rpc_request_t req = {
        .service_id = LOOM_IRIS_SERVICE, .method_id = LOOM_RPC_STATUS,
        .payload = payload, .payload_size = size,
    };
    size_t bytes;
    assert(loom506_rpc(&req, reply, sizeof(reply), &bytes) == ESP_OK && bytes == sizeof(reply));
    assert(reply[0] == 1 && loom506_read(reply + 4, 8) == iris.boot_id &&
           loom506_read(reply + 20, 4) == 0);
}

static int intent(lua_State *vm)
{
    assert(vm == s_resident_launcher.vm && s_resident_launcher.admitted);
    const char *kind = luaL_checkstring(vm, 1);
    const lua_Integer views = luaL_checkinteger(vm, 2);
    const char *text = luaL_checkstring(vm, 3);
    const uint8_t query = 1;
    rpc(&query, 1);
    unsigned action = 0;
    if (!strcmp(kind, "open")) {
        assert((step == 0 || step == 2) && views == step / 2 && reply[1] == LOOM506_LAUNCHER);
        if (step == 0) assert(load_count == 0 && reply[2] == LOOM506_NONE && text[0] == '\0');
        else assert(reply[2] == (local_touch ? LOOM506_NONE : LOOM506_APPLIED));
        action = LOOM506_OPEN_DEMO;
    } else if (!strcmp(kind, "back")) {
        assert((step == 1 || step == 3) && views == (step + 1) / 2 && reply[1] == LOOM506_DEMO);
        assert(reply[2] == (local_touch ? LOOM506_NONE : fail_scheduler ? LOOM506_ACTION_FAILED : LOOM506_APPLIED));
        assert(!strcmp(text, fail_scheduler ? "Runtime FAIL\nSelf-test did not complete"
                                           : "Runtime PASS\nTimer fired; service stopped"));
        assert(load_count == (fail_scheduler ? (step + 1) / 2 : 1));
        action = LOOM506_BACK;
    } else {
        assert(step == 4 && !strcmp(kind, "exit") && views == 2 && reply[1] == LOOM506_LAUNCHER);
    }
    assert(loom506_read(reply + 16, 4) == (local_touch ? 0 : step));
    if (action && !local_touch) {
        uint8_t p[LOOM506_QUERY_BYTES] = {1, action};
        loom506_write(p + 4, iris.boot_id, 8);
        loom506_write(p + 12, loom506_read(reply + 12, 4), 4);
        rpc(p, sizeof(p));
        assert(reply[2] == LOOM506_QUEUED);
    }
    ++step;
    lua_pushboolean(vm, true);
    return 1;
}

static int yes(lua_State *vm) { lua_pushboolean(vm, true); return 1; }
static int loom_borrow_lvgl_open(lua_State *vm)
{
    lua_getfield(vm, LUA_REGISTRYINDEX, "fixture");
    return 1;
}
static int lua_launcher_touch(lua_State *vm)
{
    static const luaL_Reg methods[] = {{"is_available", yes}, {"is_registered", yes}, {NULL, NULL}};
    luaL_newlib(vm, methods);
    return 1;
}

#include "execute_extract.inc"

static void call(lua_State *vm, int n, int results)
{
    if (lua_pcall(vm, n, results, 0) != LUA_OK) {
        fprintf(stderr, "Lua test failed: %s\n", lua_tostring(vm, -1));
        assert(false);
    }
}

int main(int argc, char **argv)
{
    assert(argc == 3);
    fail_scheduler = !strcmp(argv[1], "missing-timer-module");
    local_touch = !strcmp(argv[1], "local-touch");
    assert(fail_scheduler || local_touch || !strcmp(argv[1], "usb"));
    lua_State *vm = luaL_newstate();
    assert(vm);
    s_resident_launcher.vm = vm;
    lua_pushcfunction(vm, intent);
    lua_setglobal(vm, "test_intent");
    lua_pushboolean(vm, local_touch);
    lua_setglobal(vm, "test_local");
    lua_launcher_base(vm);
    assert(luaL_loadfile(vm, argv[2]) == LUA_OK);
    call(vm, 0, 1);
    lua_setfield(vm, LUA_REGISTRYINDEX, "fixture");
    lua_pushcfunction(vm, lua_launcher_execute);
    call(vm, 0, 1); /* Real begin(): no Runtime work before first-frame admission. */
    assert(load_count == 0);
    s_resident_launcher.admitted = true;
    loom506_publish(LOOM506_LAUNCHER);
    call(vm, 0, 1);
    assert(step == 5 && !strcmp(lua_tostring(vm, -1), "user_exit"));
    assert(loom506.view == LOOM506_CLOSING);
    lua_close(vm);
    printf("PASS 508 %s\n", argv[1]);
}
