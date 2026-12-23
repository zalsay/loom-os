#include "loom_lua.h"
#include "loom_lua_internal.h"
#include "loom_control.h"
#include "lua.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

typedef struct { uint64_t now, step; } clock_tst;
static uint64_t tick(void *ctx)
{
    clock_tst *c = ctx;
    uint64_t result = c->now;
    c->now += c->step;
    return result;
}
static void run(const char *text, loom_lua_status_t expected, uint64_t step)
{
    clock_tst clock = {100, step};
    loom_lua_report_t r;
    assert(loom_lua_probe_text(text, strlen(text), tick, &clock, 200,
        LOOM_LUA_MAX_MEMORY, &r) == expected);
    assert(r.status == expected && r.peak_bytes <= LOOM_LUA_MAX_MEMORY);
    assert(r.remaining_bytes == 0 && r.deadline_checks > 0);
}
int main(void)
{
    assert(LUA_VERSION_NUM == 505 && sizeof(lua_Integer) == 4 && sizeof(lua_Number) == 4);
    clock_tst clock = {100, 0};
    loom_lua_report_t r;
    assert(loom_lua_smoke(tick, &clock, 200, LOOM_LUA_MAX_MEMORY, &r) == LOOM_LUA_OK);
    assert(r.remaining_bytes == 0 && r.peak_bytes > 0);
    puts("PASS real_lua_5_5_32bit_fixed_smoke");
    run("local = broken", LOOM_LUA_SCRIPT_ERROR, 0);
    puts("PASS syntax_failure_protected");
    run("return missing()", LOOM_LUA_SCRIPT_ERROR, 0);
    puts("PASS runtime_failure_protected");
    run("while true do end", LOOM_LUA_EXPIRED, 1);
    puts("PASS instruction_deadline_cancels_loop");
    run("local t={}; while true do t[#t+1]={} end", LOOM_LUA_NO_MEMORY, 0);
    puts("PASS running_allocation_quota");
    run("if io or os or package or debug or coroutine or require or load or loadfile or dofile or pcall or setmetatable then return 0 end; return 42", LOOM_LUA_OK, 0);
    puts("PASS no_libraries_or_escape_globals");
    run("\x1bLua", LOOM_LUA_SCRIPT_ERROR, 0);
    puts("PASS bytecode_rejected_text_only");
    const char *bad[] = {"return 41", "return '42'", "return 42.0", "return 42,43", "return", "return true"};
    for (unsigned i=0; i<sizeof(bad)/sizeof(bad[0]); ++i) run(bad[i], LOOM_LUA_BAD_RESULT, 0);
    puts("PASS strict_single_integer_result");
    assert(loom_lua_smoke(tick, &clock, 100, LOOM_LUA_MAX_MEMORY, &r) == LOOM_LUA_EXPIRED);
    assert(r.peak_bytes == 0 && r.remaining_bytes == 0);
    puts("PASS expired_before_state_allocation");
    assert(loom_lua_smoke(NULL, &clock, 200, 4096, &r) == LOOM_LUA_INVALID);
    assert(loom_lua_smoke(tick, &clock, 200, 4096, NULL) == LOOM_LUA_INVALID);
    assert(loom_lua_smoke(tick, &clock, 200, 0, &r) == LOOM_LUA_INVALID);
    assert(loom_lua_smoke(tick, &clock, 200, LOOM_LUA_MAX_MEMORY+1, &r) == LOOM_LUA_INVALID);
    assert(loom_lua_smoke(tick, &clock, 10101, 4096, &r) == LOOM_LUA_INVALID);
    assert(loom_lua_probe_text(NULL, 1, tick, &clock, 200, 4096, &r) == LOOM_LUA_INVALID);
    assert(loom_lua_probe_text("", 0, tick, &clock, 200, 4096, &r) == LOOM_LUA_INVALID);
    assert(loom_lua_probe_text("return 42", 4097, tick, &clock, 200, 4096, &r) == LOOM_LUA_INVALID);
    puts("PASS invalid_arguments_bounded");
    const size_t budgets[] = {1,16,64,256,1024,4096,8192,16384,32768,65536,262144};
    unsigned memory_failures = 0, successes = 0;
    for (unsigned i=0; i<sizeof(budgets)/sizeof(budgets[0]); ++i) {
        int status=loom_lua_smoke(tick, &clock, 200, budgets[i], &r);
        assert(status==LOOM_LUA_NO_MEMORY || status==LOOM_LUA_OK);
        assert(r.remaining_bytes==0 && r.peak_bytes<=budgets[i]);
        if (status==LOOM_LUA_NO_MEMORY) ++memory_failures; else ++successes;
    }
    assert(memory_failures>0 && successes>0);
    puts("PASS state_and_parser_oom_sweep_no_panic");
    for (unsigned i=0; i<100; ++i) {
        assert(loom_lua_smoke(tick, &clock, 200, LOOM_LUA_MAX_MEMORY, &r)==LOOM_LUA_OK);
        assert(r.remaining_bytes==0);
    }
    puts("PASS repeated_states_release_all_lua_allocations");
    /* Bare-engine success must NOT weaken the Runtime's capability contract. */
    for (unsigned caps=0; caps<LOOM_REQUIRED_CAPS; ++caps) {
        loom_control_t control;
        uint32_t job=0;
        loom_control_init(&control, caps);
        assert(loom_control_submit(&control,1,LOOM_OP_START,0,100,100,&job)==LOOM_UNSUPPORTED);
        assert(loom_control_submit(&control,2,LOOM_OP_TEST,LOOM_TEST_LUA_SMOKE,100,100,&job)==LOOM_UNSUPPORTED);
        assert(!control.start_attempted && !control.submitted && !control.runtime_verified);
        assert(loom_control_verify_runtime(&control)==LOOM_NOT_READY);
    }
    puts("PASS all_partial_capabilities_reject_start_and_test");
    puts("LUA_SCENARIOS_PASS=13; ASAN_UBSAN; DEVICE0; RUNTIME_NOT_READY");
    return 0;
}
