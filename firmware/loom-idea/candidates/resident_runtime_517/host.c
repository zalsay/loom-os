#include "storage_host.inc"
#include "loom_system_assets.h"
#include "loom_system_sha256.h"
#include <CommonCrypto/CommonDigest.h>
#include <stdbool.h>
#include <string.h>
#include <stdio.h>
#include "lvgl.h"

bool loom_system_sha256(const unsigned char *data, size_t size, unsigned char digest[32])
{
    return CC_SHA256(data, (CC_LONG)size, digest) != NULL;
}

static struct { lua_State *vm; bool admitted, returned; } s_resident_launcher;
#include "loom_launcher_control.h"
static enum loom506_view last_view;
static unsigned polls, clock_reads;
static bool remote_exit;
static int64_t esp_timer_get_time(void) { ++clock_reads; return 1000000 + polls * 20000; }
void loom506_publish(enum loom506_view view) { last_view = view; }
void loom508_publish_demo(bool passed) { (void)passed; abort(); }
unsigned loom506_take(void)
{
    assert(++polls < 100);
    return remote_exit ? LOOM506_EXIT : 0;
}
#include "loom_launcher_control_lua.inc"

static int available(lua_State *L) { lua_pushboolean(L, 1); return 1; }
static int lua_launcher_touch(lua_State *L)
{
    lua_newtable(L);
    lua_pushcfunction(L, available);
    lua_setfield(L, -2, "is_available");
    lua_pushcfunction(L, available);
    lua_setfield(L, -2, "is_registered");
    return 1;
}
static int loom_borrow_lvgl_open(lua_State *L)
{
    lua_getglobal(L, "preview_lvgl");
    return 1;
}
#include "loom_launcher_entry_499.inc"

static int run_resident(lua_State *L, const char *driver)
{
    s_resident_launcher.vm = L;
    remote_exit = getenv("LOOM_REMOTE_EXIT") != NULL;
    lua_pushcfunction(L, lua_launcher_execute);
    if (lua_pcall(L, 0, 1, 0)) return 1;
    assert(lua_isfunction(L, -1) && !polls && !clock_reads);
    assert(lv_obj_get_child_count(lv_screen_active()) == 2);
    if (luaL_loadfilex(L, driver, "t") || lua_pcall(L, 0, 0, 0)) return 1;
    s_resident_launcher.admitted = true;
    loom506_publish(LOOM506_LAUNCHER);
    if (lua_pcall(L, 0, 1, 0)) return 1;
    assert(lua_type(L, -1) == LUA_TSTRING && !strcmp(lua_tostring(L, -1), "user_exit"));
    assert(last_view == LOOM506_CLOSING && polls && (remote_exit || clock_reads));
    assert(!remote_exit || polls == 1);
    s_resident_launcher.returned = true;
    puts(remote_exit ? "PASS simulated USB exit" : "PASS resident loop / clock / local exit");
    lv_obj_clean(lv_screen_active());
    return 0;
}
#undef luaL_openlibs
#define luaL_openlibs(L) ((void)0)
#undef luaL_dofile
#define luaL_dofile(L, path) run_resident(L, path)
#include "bridge.inc"
