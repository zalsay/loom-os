#pragma once
#include <stddef.h>
#include <stdint.h>

#define LOOM_LUA_MAX_MEMORY (256u * 1024u)
#define LOOM_LUA_MAX_DURATION_MS 10000u

typedef uint64_t (*loom_lua_clock_t)(void *context);
typedef enum {
    LOOM_LUA_OK, LOOM_LUA_INVALID, LOOM_LUA_EXPIRED,
    LOOM_LUA_NO_MEMORY, LOOM_LUA_SCRIPT_ERROR, LOOM_LUA_BAD_RESULT
} loom_lua_status_t;

typedef struct {
    loom_lua_status_t status;
    size_t peak_bytes;
    size_t remaining_bytes;
    unsigned deadline_checks;
    unsigned loaded_modules;
} loom_lua_report_t;

/* Owner-task-only, new state per call, fixed script and no standard libraries.
 * Absolute monotonic deadline, cooperative hook every 100 Lua instructions.
 * Parsing (bounded source) and allocator calls cannot be hard-preempted.
 * This diagnoses the bare engine, not cap_lua, Loom bootstrap, UI or touch.
 * Memory quota covers Lua allocator requests, not C stack/allocator overhead.
 * clock must be monotonic, non-blocking, and valid until this call returns. */
loom_lua_status_t loom_lua_smoke(loom_lua_clock_t clock, void *context,
    uint64_t deadline_ms, size_t memory_limit, loom_lua_report_t *report);

/* Same owner/deadline/quota contract, but executes three pinned, read-only Loom
 * core modules with base/table helpers and exact-name require. No package, IO,
 * device storage, display, touch or Launcher. Not an untrusted-code sandbox.
 * State/cache are discarded on every call, including failures. */
loom_lua_status_t loom_lua_core_smoke(loom_lua_clock_t clock, void *context,
    uint64_t deadline_ms, size_t memory_limit, loom_lua_report_t *report);
