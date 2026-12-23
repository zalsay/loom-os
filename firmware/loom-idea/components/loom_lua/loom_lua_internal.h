#pragma once
#include "loom_lua.h"

/* Internal bounded text runner for engine tests; NEVER expose to RPC.
 * Requires one integer result equal to 42. No libraries are opened. */
loom_lua_status_t loom_lua_probe_text(const char *text, size_t size,
    loom_lua_clock_t clock, void *context, uint64_t deadline_ms,
    size_t memory_limit, loom_lua_report_t *report);

/* Test-only core-profile text runner; never an RPC or user script entry. */
loom_lua_status_t loom_lua_core_text(const char *text, size_t size,
    loom_lua_clock_t clock, void *context, uint64_t deadline_ms,
    size_t memory_limit, loom_lua_report_t *report);
