#include "loom_lua.h"
#include "loom_lua_internal.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

typedef struct { uint64_t now, step; } fake_clock_t;
static uint64_t tick(void *ctx)
{
    fake_clock_t *c=ctx;
    uint64_t value=c->now;
    c->now+=c->step;
    return value;
}
static loom_lua_report_t run(const char *text, loom_lua_status_t expected, uint64_t step)
{
    fake_clock_t clock={100,step};
    loom_lua_report_t report;
    assert(loom_lua_core_text(text,strlen(text),tick,&clock,200,LOOM_LUA_MAX_MEMORY,&report)==expected);
    assert(report.remaining_bytes==0 && report.peak_bytes<=LOOM_LUA_MAX_MEMORY);
    assert(report.deadline_checks>0);
    return report;
}
int main(void)
{
    fake_clock_t clock={100,0};
    loom_lua_report_t report;
    assert(loom_lua_core_smoke(tick,&clock,200,LOOM_LUA_MAX_MEMORY,&report)==LOOM_LUA_OK);
    assert(report.loaded_modules==3 && report.remaining_bytes==0);
    puts("PASS actual_three_loom_modules_and_five_navigation_actions");
    report=run("local n=require('core.navigation'); assert(not n.has_pending()); return 42",LOOM_LUA_OK,0);
    assert(report.loaded_modules==2);
    puts("PASS_bom_crlf_and_real_dependency_loading");
    report=run("local e=require('core.errors'); assert(rawequal(e,require('core.errors'))); return 42",LOOM_LUA_OK,0);
    assert(report.loaded_modules==1);
    puts("PASS_per_state_module_cache_identity");
    run("assert(io==nil and os==nil and package==nil and debug==nil and coroutine==nil); "
        "assert(load==nil and loadfile==nil and dofile==nil and print==nil and warn==nil); "
        "assert(collectgarbage==nil); return 42",LOOM_LUA_OK,0);
    puts("PASS_no_filesystem_native_loader_dynamic_code_or_output_globals");
    const char *missing[]={"require('lvgl')","require('loom_touch')","require('storage')","require('main')",
        "require('core/errors')","require('../core.errors')","require('/nand/main.lua')","require('Core.errors')"};
    for (unsigned i=0;i<sizeof(missing)/sizeof(missing[0]);++i) run(missing[i],LOOM_LUA_SCRIPT_ERROR,0);
    puts("PASS_missing_hardware_and_noncanonical_names_rejected");
    run("require('core.errors\\0suffix')",LOOM_LUA_SCRIPT_ERROR,0);
    run("require({})",LOOM_LUA_SCRIPT_ERROR,0);
    run("require(42)",LOOM_LUA_SCRIPT_ERROR,0);
    puts("PASS_nul_and_nonstrings_rejected");
    run("local n=require('core.navigation'); local a,e=n.enqueue({type='bad'}); "
        "assert(a==nil and e.code=='E_INVALID_ARG' and not n.has_pending()); return 42",LOOM_LUA_OK,0);
    puts("PASS_real_navigation_argument_failure");
    run("local n=require('core.navigation'); assert(n.enqueue({type='home'})); "
        "local a,e=n.process_next(); assert(a==nil and e.code=='E_BUSY' and n.has_pending()); return 42",LOOM_LUA_OK,0);
    puts("PASS_missing_handler_preserves_queue");
    run("local n=require('core.navigation'); n.set_handler(function() error('fixed') end); "
        "n.enqueue({type='home'}); local a,e=n.process_next(); assert(a==nil and e.code=='E_CRASH'); "
        "n.set_handler(function() return true end); n.enqueue({type='back'}); "
        "assert(n.process_next()); return 42",LOOM_LUA_OK,0);
    puts("PASS_handler_failure_and_processing_flag_recovery");
    run("local n=require('core.navigation'); n.set_handler(function() assert(n.process_next()==false); return true end); "
        "n.enqueue({type='home'}); n.enqueue({type='back'}); assert(n.process_next()); assert(n.has_pending()); "
        "n.clear(); assert(not n.has_pending()); return 42",LOOM_LUA_OK,0);
    puts("PASS_reentry_guard_and_clear");
    run("local e=require('core.errors'); assert(e.new('unknown','message').code=='E_IO'); "
        "local a=e.new('E_BUSY','busy'); assert(e.is_error(a) and rawequal(a,e.wrap('E_IO','x',a))); return 42",LOOM_LUA_OK,0);
    puts("PASS_real_error_contract");
    run("local = bad",LOOM_LUA_SCRIPT_ERROR,0);
    run("require('core.errors'); error('fixed')",LOOM_LUA_SCRIPT_ERROR,0);
    run("\x1bLua",LOOM_LUA_SCRIPT_ERROR,0);
    puts("PASS_syntax_runtime_and_bytecode_failures_protected");
    run("local n=require('core.navigation'); while true do end",LOOM_LUA_EXPIRED,1);
    assert(loom_lua_core_smoke(tick,&clock,100,LOOM_LUA_MAX_MEMORY,&report)==LOOM_LUA_EXPIRED);
    assert(report.peak_bytes==0 && report.loaded_modules==0);
    puts("PASS_cooperative_deadline_and_preallocation_expiry");
    const size_t budgets[]={1,16,64,256,1024,4096,8192,16384,32768,65536,262144};
    unsigned fails=0,success=0;
    for (unsigned i=0;i<sizeof(budgets)/sizeof(budgets[0]);++i) {
        int status=loom_lua_core_smoke(tick,&clock,200,budgets[i],&report);
        assert(status==LOOM_LUA_NO_MEMORY || status==LOOM_LUA_OK);
        assert(report.remaining_bytes==0 && report.peak_bytes<=budgets[i]);
        if (status==LOOM_LUA_OK) ++success; else ++fails;
    }
    assert(fails>0 && success>0);
    puts("PASS_setup_module_parser_and_execution_oom_sweep_no_panic");
    for (unsigned i=0;i<100;++i) {
        report=run("local n=require('core.navigation'); assert(not n.has_pending()); "
            "assert(n.enqueue({type='home'})); return 42",LOOM_LUA_OK,0);
        assert(report.loaded_modules==2);
    }
    puts("PASS_100_states_no_module_queue_leak");
    run("require('core.errors'); return 41",LOOM_LUA_BAD_RESULT,0);
    run("require('core.errors'); return '42'",LOOM_LUA_BAD_RESULT,0);
    run("require('core.errors'); return 42,43",LOOM_LUA_BAD_RESULT,0);
    assert(loom_lua_core_smoke(NULL,&clock,200,LOOM_LUA_MAX_MEMORY,&report)==LOOM_LUA_INVALID);
    assert(loom_lua_core_smoke(tick,&clock,200,LOOM_LUA_MAX_MEMORY,NULL)==LOOM_LUA_INVALID);
    puts("PASS_strict_result_and_invalid_input_contract");
    puts("CORE_SCENARIOS_PASS=16; REAL_LOOM_MODULES; ASAN_UBSAN; DEVICE0; RUNTIME_NOT_READY");
    return 0;
}
