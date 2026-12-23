#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "lauxlib.h"
#include "lualib.h"

static bool fail_alloc;

/* Simulate reused storage deterministically without treating it as a pointer. */
static lua_State *dirty_newstate(void)
{
    if (fail_alloc) return NULL;
    lua_State *vm = luaL_newstate();
    assert(vm);
    memset(lua_getextraspace(vm), 0xa5, LUA_EXTRASPACE);
    return vm;
}

#define luaL_newstate dirty_newstate
#include "factory.inc"
#undef luaL_newstate

typedef struct { volatile bool *stop_requested; } cap_lua_exec_ctx_t;
#include "stop.inc"

typedef struct { bool dead; int callback_ref; } lua_lvgl_event_sub_t;
static struct { bool runtime_initialized; } s_lvgl = {true};
static lua_lvgl_event_sub_t event;
static bool queued;
static int64_t now_us;
static unsigned pops;
static int64_t esp_timer_get_time(void) { return now_us; }
static void vTaskDelay(int ms) { now_us += ms * 1000; }
#define pdMS_TO_TICKS(ms) (ms)
#define ESP_LOGE(tag, ...) fprintf(stderr, __VA_ARGS__)
static lua_lvgl_event_sub_t *lua_lvgl_pop_event_with_drain(lua_State *vm)
{
    (void)vm;
    pops++;
    if (!queued) return NULL;
    queued = false;
    return &event;
}
static void lua_lvgl_destroy_dead_sub(lua_State *vm, lua_lvgl_event_sub_t *sub)
{
    (void)vm;
    (void)sub;
    assert(!"unexpected dead subscription");
}
#include "events.inc"

static void require_lua_ok(lua_State *vm, int status)
{
    if (status != LUA_OK) fprintf(stderr, "%s\n", lua_tostring(vm, -1));
    assert(status == LUA_OK);
}

int main(int argc, char **argv)
{
    assert(argc == 3);
    lua_State *vm = dirty_newstate();
    const unsigned char *raw = lua_getextraspace(vm);
    for (size_t i = 0; i < LUA_EXTRASPACE; i++) assert(raw[i] == 0xa5);
    lua_close(vm);
    puts("PASS 504 constructor control leaves the prefilled host slot untouched");

    fail_alloc = true;
    assert(!loom_launcher_new_vm());
    fail_alloc = false;
    puts("PASS allocation failure remains NULL");

    vm = loom_launcher_new_vm();
    assert(vm && !cap_lua_get_exec_ctx(vm) && !cap_lua_runtime_stop_requested(vm));
    lua_State *child = lua_newthread(vm);
    assert(child && !cap_lua_get_exec_ctx(child) && !cap_lua_runtime_stop_requested(child));
    lua_pop(vm, 1);
    puts("PASS standalone VM and coroutine inherit no job context");

    luaL_openlibs(vm);
    lua_pushcfunction(vm, lua_lvgl_process_events);
    lua_setglobal(vm, "native_process_events");
    require_lua_ok(vm, luaL_dofile(vm, argv[1]));
    require_lua_ok(vm, luaL_dofile(vm, argv[2]));
    lua_getfield(vm, -1, "begin");
    require_lua_ok(vm, lua_pcall(vm, 0, 1, 0));
    assert(lua_isfunction(vm, -1) && !pops);
    lua_getglobal(vm, "fixture_exit_event");
    event.callback_ref = luaL_ref(vm, LUA_REGISTRYINDEX);
    queued = true;
    require_lua_ok(vm, lua_pcall(vm, 0, 1, 0));
    assert(lua_type(vm, -1) == LUA_TSTRING && !strcmp(lua_tostring(vm, -1), "user_exit"));
    assert(!queued && pops >= 1 && now_us == 20000);
    lua_close(vm);
    puts("PASS actual Launcher enters process_events(20), dispatches callback, and exits");

    vm = luaL_newstate();
    assert(vm);
    volatile bool stop = false;
    cap_lua_exec_ctx_t job = {.stop_requested = &stop};
    cap_lua_set_exec_ctx(vm, &job);
    child = lua_newthread(vm);
    assert(!cap_lua_runtime_stop_requested(vm) && !cap_lua_runtime_stop_requested(child));
    stop = true;
    assert(cap_lua_runtime_stop_requested(vm) && cap_lua_runtime_stop_requested(child));
    unsigned before = pops;
    assert(lua_lvgl_drain_events_for(child, 20) == 0 && pops == before);
    lua_close(vm);
    puts("PASS managed jobs and coroutines still honor cancellation");
}
