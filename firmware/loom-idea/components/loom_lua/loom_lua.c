#include "loom_lua_internal.h"
#include "lua.h"
#include "lauxlib.h"
#include "lualib.h"
#include "loom_core_assets.h"
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>

_Static_assert(LUA_VERSION_NUM == 505, "Pinned Lua 5.5 three-argument state API");
_Static_assert(LUAI_MAXSTACK == 1000000, "Match pinned host/IDF Lua stack configuration");
_Static_assert(sizeof(lua_Integer) == 4, "Match pinned ESP Lua 32-bit integers");
_Static_assert(sizeof(lua_Number) == 4, "Match pinned ESP Lua 32-bit numbers");

typedef struct {
    const char *text;
    size_t size, limit, used, peak;
    loom_lua_clock_t clock;
    void *clock_context;
    uint64_t deadline;
    unsigned checks, loaded_modules;
    bool expired, valid_result, core_profile;
} probe_t;

static void *limited_alloc(void *ud, void *ptr, size_t old_size, size_t new_size)
{
    probe_t *p = ud;
    /* With ptr==NULL, Lua passes a type tag in old_size, not an allocation. */
    if (ptr == NULL) old_size = 0;
    if (new_size == 0) {
        free(ptr);
        p->used -= old_size;
        return NULL;
    }
    size_t base = p->used - old_size;
    if (new_size > p->limit - base) return NULL;
    void *result = realloc(ptr, new_size);
    if (result != NULL) {
        p->used = base + new_size;
        if (p->used > p->peak) p->peak = p->used;
    }
    return result; /* realloc failure leaves both allocation and accounting intact. */
}

static bool expired(probe_t *p)
{
    ++p->checks;
    if (p->clock(p->clock_context) >= p->deadline) p->expired = true;
    return p->expired;
}

static void deadline_hook(lua_State *L, lua_Debug *ar)
{
    (void)ar;
    probe_t *p = *(probe_t **)lua_getextraspace(L);
    if (expired(p)) {
        lua_pushnil(L); /* No allocation to manufacture a timeout message. */
        lua_error(L);
    }
}

static int core_require(lua_State *L)
{
    probe_t *p = *(probe_t **)lua_getextraspace(L);
    size_t length = 0;
    if (lua_type(L, 1) != LUA_TSTRING)
        return luaL_error(L, "fixed module name required");
    const char *name = lua_tolstring(L, 1, &length);
    const loom_core_asset_t *asset = NULL;
    for (size_t i = 0; i < sizeof(loom_core_assets)/sizeof(loom_core_assets[0]); ++i) {
        const loom_core_asset_t *candidate = &loom_core_assets[i];
        if (length == strlen(candidate->name) && memcmp(name, candidate->name, length) == 0) {
            asset = candidate;
            break;
        }
    }
    if (asset == NULL) return luaL_error(L, "module not in fixed core assets");
    if (expired(p)) { lua_pushnil(L); return lua_error(L); }
    lua_settop(L, 1);
    lua_getfield(L, LUA_REGISTRYINDEX, "loom.core.loaded");
    lua_pushvalue(L, 1);
    lua_rawget(L, 2);
    if (lua_istable(L, -1)) return 1;
    if (!lua_isnil(L, -1)) return luaL_error(L, "core module cycle or previous failure");
    lua_pop(L, 1);
    lua_pushvalue(L, 1);
    lua_pushboolean(L, 1); /* Mark loading; failed loads never become a module. */
    lua_rawset(L, 2);
    if (luaL_loadbufferx(L, (const char *)asset->text, asset->size, asset->name, "t") != LUA_OK)
        return lua_error(L);
    lua_call(L, 0, 1);
    if (!lua_istable(L, -1)) return luaL_error(L, "core module must return a table");
    lua_pushvalue(L, 1);
    lua_pushvalue(L, -2);
    lua_rawset(L, 2);
    ++p->loaded_modules;
    return 1;
}

static void setup_core(lua_State *L)
{
    /* All setup/allocation is inside protected_probe's outer lua_pcall. */
    luaL_requiref(L, "_G", luaopen_base, 1);
    lua_pop(L, 1);
    luaL_requiref(L, "table", luaopen_table, 1);
    lua_pop(L, 1);
    const char *removed[] = {"dofile", "loadfile", "load", "print", "warn", "collectgarbage"};
    for (size_t i = 0; i < sizeof(removed)/sizeof(removed[0]); ++i) {
        lua_pushnil(L);
        lua_setglobal(L, removed[i]);
    }
    lua_newtable(L);
    lua_setfield(L, LUA_REGISTRYINDEX, "loom.core.loaded");
    lua_pushcfunction(L, core_require);
    lua_setglobal(L, "require");
}

static int protected_probe(lua_State *L)
{
    probe_t *p = *(probe_t **)lua_getextraspace(L);
    /* Compilation, errors and execution are INSIDE the outer protected call.
     * In particular, allocation failure must not reach Lua's panic handler. */
    if (p->core_profile) setup_core(L);
    if (luaL_loadbufferx(L, p->text, p->size, "=loom-fixed-probe", "t") != LUA_OK)
        return lua_error(L);
    if (expired(p)) { lua_pushnil(L); return lua_error(L); }
    lua_call(L, 0, LUA_MULTRET);
    p->valid_result = lua_gettop(L) == 1 && lua_isinteger(L, -1) && lua_tointeger(L, -1) == 42;
    return 0;
}

static loom_lua_status_t run_text(const char *text, size_t size,
    loom_lua_clock_t clock, void *context, uint64_t deadline_ms,
    size_t memory_limit, loom_lua_report_t *report, bool core_profile)
{
    if (report == NULL) return LOOM_LUA_INVALID;
    *report = (loom_lua_report_t){.status = LOOM_LUA_INVALID};
    if (text == NULL || size == 0 || size > 4096 || clock == NULL ||
        memory_limit == 0 || memory_limit > LOOM_LUA_MAX_MEMORY)
        return report->status;
    uint64_t now = clock(context);
    if (deadline_ms <= now) return report->status = LOOM_LUA_EXPIRED;
    if (deadline_ms - now > LOOM_LUA_MAX_DURATION_MS) return report->status;
    probe_t p = {.text = text, .size = size, .limit = memory_limit,
        .clock = clock, .clock_context = context, .deadline = deadline_ms,
        .core_profile = core_profile};
    /* Lua 5.5 takes a string-hash seed. This deterministic seed is suitable
     * only for our fixed diagnostic, not a general untrusted-code service. */
    lua_State *L = lua_newstate(limited_alloc, &p, 0x4c4f4f4du);
    int status = LUA_ERRMEM;
    if (L != NULL) {
        *(probe_t **)lua_getextraspace(L) = &p;
        lua_sethook(L, deadline_hook, LUA_MASKCOUNT, 100);
        /* Zero-upvalue C function push does not allocate (pinned lapi.c). */
        lua_pushcfunction(L, protected_probe);
        status = lua_pcall(L, 0, 0, 0);
        lua_close(L);
    }
    (void)expired(&p); /* Parsing, close or a short chunk may cross the deadline. */
    report->peak_bytes = p.peak;
    report->remaining_bytes = p.used;
    report->deadline_checks = p.checks;
    report->loaded_modules = p.loaded_modules;
    if (p.expired) report->status = LOOM_LUA_EXPIRED;
    else if (status == LUA_ERRMEM) report->status = LOOM_LUA_NO_MEMORY;
    else if (status != LUA_OK) report->status = LOOM_LUA_SCRIPT_ERROR;
    else report->status = p.valid_result ? LOOM_LUA_OK : LOOM_LUA_BAD_RESULT;
    if (p.used != 0) report->status = LOOM_LUA_SCRIPT_ERROR;
    return report->status;
}

loom_lua_status_t loom_lua_probe_text(const char *text, size_t size,
    loom_lua_clock_t clock, void *context, uint64_t deadline_ms,
    size_t memory_limit, loom_lua_report_t *report)
{
    return run_text(text, size, clock, context, deadline_ms, memory_limit, report, false);
}

loom_lua_status_t loom_lua_core_text(const char *text, size_t size,
    loom_lua_clock_t clock, void *context, uint64_t deadline_ms,
    size_t memory_limit, loom_lua_report_t *report)
{
    return run_text(text, size, clock, context, deadline_ms, memory_limit, report, true);
}

loom_lua_status_t loom_lua_smoke(loom_lua_clock_t clock, void *context,
    uint64_t deadline_ms, size_t memory_limit, loom_lua_report_t *report)
{
    static const char script[] = "local n=0; for i=1,6 do n=n+7 end; return n";
    return loom_lua_probe_text(script, sizeof(script)-1, clock, context,
        deadline_ms, memory_limit, report);
}

loom_lua_status_t loom_lua_core_smoke(loom_lua_clock_t clock, void *context,
    uint64_t deadline_ms, size_t memory_limit, loom_lua_report_t *report)
{
    static const char script[] =
        "local errors=require('core.errors'); local navigation=require('core.navigation'); "
        "local nav=require('api.nav').new(); local seen=0; "
        "assert(errors.new('E_BUSY','busy').code=='E_BUSY'); "
        "local ok,err=navigation.enqueue({type='unknown'}); "
        "assert(ok==nil and err.code=='E_INVALID_ARG'); "
        "assert(navigation.set_handler(function(action) seen=seen+1; return true end)); "
        "assert(nav.home() and nav.settings() and nav.back() and nav.open('fixed') and nav.reload()); "
        "for i=1,5 do assert(navigation.process_next()) end; "
        "assert(seen==5 and not navigation.has_pending()); navigation.clear(); return 42";
    return loom_lua_core_text(script, sizeof(script)-1, clock, context,
        deadline_ms, memory_limit, report);
}
