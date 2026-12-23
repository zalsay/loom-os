#include "loom_owner.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

#define TOKEN ((uintptr_t)42)
#define CAPS LOOM_OWNER_DISPLAY_TOUCH
#define EQ(a,b) assert((a) == (b))
#define UNCHANGED(o,expression,want) do { loom_owner_t saved; memcpy(&saved,&(o),sizeof(o)); \
    EQ((expression),(want)); assert(memcmp(&saved,&(o),sizeof(o)) == 0); } while (0)

static loom_owner_t idle(void)
{
    loom_owner_t o = {0}; EQ(loom_owner_bind(&o,TOKEN),LOOM_OK); return o;
}
static loom_owner_t initializing(void)
{
    loom_owner_t o = idle(); EQ(loom_owner_begin_init(&o,TOKEN,100,10),LOOM_OK); return o;
}
static loom_owner_t ready(void)
{
    loom_owner_t o = initializing();
    EQ(loom_owner_finish_init(&o,TOKEN,101,LOOM_OK,CAPS),LOOM_OK); return o;
}
static loom_owner_t probing(void)
{
    loom_owner_t o = ready();
    EQ(loom_owner_begin_probe(&o,TOKEN,LOOM_TEST_UI_TOUCH_READY,102,10),LOOM_OK); return o;
}

static void bind_validation(void)
{
    loom_owner_t o = {0}; EQ(loom_owner_bind(NULL,TOKEN),LOOM_INVALID);
    UNCHANGED(o,loom_owner_bind(&o,0),LOOM_INVALID);
    EQ(loom_owner_bind(&o,TOKEN),LOOM_OK); EQ(o.state,LOOM_OWNER_IDLE);
}
static void bind_once_and_owner(void)
{
    loom_owner_t o = idle(); UNCHANGED(o,loom_owner_bind(&o,7),LOOM_DUPLICATE);
    UNCHANGED(o,loom_owner_begin_init(&o,7,100,10),LOOM_INVALID);
    UNCHANGED(o,loom_owner_begin_init(&o,0,100,10),LOOM_INVALID);
}
static void init_invalid_budget(void)
{
    loom_owner_t o = idle();
    UNCHANGED(o,loom_owner_begin_init(&o,TOKEN,100,0),LOOM_INVALID);
    UNCHANGED(o,loom_owner_begin_init(&o,TOKEN,100,10001),LOOM_INVALID);
    UNCHANGED(o,loom_owner_begin_init(&o,TOKEN,UINT64_MAX,1),LOOM_INVALID);
    EQ(loom_owner_begin_init(&o,TOKEN,UINT64_MAX-10000,10000),LOOM_OK);
    EQ(o.expires_ms,UINT64_MAX);
}
static void init_once_busy(void)
{
    loom_owner_t o = initializing(); assert(o.init_attempted);
    UNCHANGED(o,loom_owner_begin_init(&o,TOKEN,101,10),LOOM_BUSY);
    EQ(loom_owner_finish_init(&o,TOKEN,101,LOOM_OK,CAPS),LOOM_OK);
    UNCHANGED(o,loom_owner_begin_init(&o,TOKEN,102,10),LOOM_DUPLICATE);
}
static void init_owner_receipt(void)
{
    loom_owner_t o = initializing();
    UNCHANGED(o,loom_owner_finish_init(&o,7,101,LOOM_OK,CAPS),LOOM_INVALID);
    EQ(o.state,LOOM_OWNER_INITIALIZING); EQ(loom_owner_capabilities(&o),0);
}
static void init_success_caps(void)
{
    loom_owner_t o = ready(); EQ(o.state,LOOM_OWNER_READY);
    EQ(loom_owner_capabilities(&o),CAPS); EQ(o.result,LOOM_OK);
    assert(!(loom_owner_capabilities(&o) & (LOOM_CAP_LUA|LOOM_CAP_STORAGE)));
    UNCHANGED(o,loom_owner_finish_init(&o,TOKEN,102,LOOM_OK,CAPS),LOOM_NOT_READY);
}
static void init_missing_or_unknown_caps(void)
{
    const uint32_t invalid[] = {0,LOOM_CAP_DISPLAY,LOOM_CAP_TOUCH,CAPS|16,CAPS|LOOM_CAP_LUA,CAPS|LOOM_CAP_STORAGE};
    for (unsigned i=0;i<sizeof(invalid)/sizeof(invalid[0]);i++) {
        loom_owner_t o = initializing();
        EQ(loom_owner_finish_init(&o,TOKEN,101,LOOM_OK,invalid[i]),LOOM_UNSUPPORTED);
        EQ(o.state,LOOM_OWNER_NEEDS_CLEANUP); EQ(loom_owner_capabilities(&o),0);
    }
}
static void init_failure_cleanup(void)
{
    loom_owner_t o = initializing();
    EQ(loom_owner_finish_init(&o,TOKEN,101,LOOM_FAILED,CAPS),LOOM_FAILED);
    EQ(o.state,LOOM_OWNER_NEEDS_CLEANUP); EQ(o.result,LOOM_FAILED);
    UNCHANGED(o,loom_owner_begin_init(&o,TOKEN,102,10),LOOM_DUPLICATE);
}
static void init_deadline_boundary(void)
{
    loom_owner_t o = initializing();
    EQ(loom_owner_finish_init(&o,TOKEN,110,LOOM_OK,CAPS),LOOM_EXPIRED);
    EQ(o.state,LOOM_OWNER_NEEDS_CLEANUP); EQ(loom_owner_capabilities(&o),0);
    o = initializing(); EQ(loom_owner_finish_init(&o,TOKEN,109,LOOM_OK,CAPS),LOOM_OK);
}
static void init_clock_rollback(void)
{
    loom_owner_t o = initializing(); EQ(loom_owner_poll(&o,TOKEN,105),LOOM_OK);
    EQ(loom_owner_finish_init(&o,TOKEN,104,LOOM_OK,CAPS),LOOM_FAILED);
    EQ(o.last_ms,105); EQ(o.state,LOOM_OWNER_NEEDS_CLEANUP);
}
static void init_poll_timeout(void)
{
    loom_owner_t o = initializing(); EQ(loom_owner_poll(&o,TOKEN,110),LOOM_EXPIRED);
    UNCHANGED(o,loom_owner_finish_init(&o,TOKEN,111,LOOM_OK,CAPS),LOOM_NOT_READY);
    EQ(loom_owner_capabilities(&o),0);
}
static void probe_requires_ready(void)
{
    loom_owner_t o = idle();
    UNCHANGED(o,loom_owner_begin_probe(&o,TOKEN,LOOM_TEST_UI_TOUCH_READY,102,10),LOOM_NOT_READY);
    o = initializing();
    UNCHANGED(o,loom_owner_begin_probe(&o,TOKEN,LOOM_TEST_UI_TOUCH_READY,102,10),LOOM_NOT_READY);
}
static void probe_fixed_test(void)
{
    loom_owner_t o = ready();
    UNCHANGED(o,loom_owner_begin_probe(&o,TOKEN,LOOM_TEST_LUA_SMOKE,102,10),LOOM_UNSUPPORTED);
    UNCHANGED(o,loom_owner_begin_probe(&o,TOKEN,0,102,10),LOOM_UNSUPPORTED);
    UNCHANGED(o,loom_owner_begin_probe(&o,TOKEN,65535,102,10),LOOM_UNSUPPORTED);
    UNCHANGED(o,loom_owner_begin_probe(&o,TOKEN,LOOM_TEST_UI_TOUCH_READY,102,0),LOOM_INVALID);
    UNCHANGED(o,loom_owner_begin_probe(&o,TOKEN,LOOM_TEST_UI_TOUCH_READY,UINT64_MAX,1),LOOM_INVALID);
    assert(!o.probe_attempted);
}
static void probe_once(void)
{
    loom_owner_t o = probing(); assert(o.probe_attempted); EQ(loom_owner_capabilities(&o),CAPS);
    UNCHANGED(o,loom_owner_begin_probe(&o,TOKEN,LOOM_TEST_UI_TOUCH_READY,103,10),LOOM_BUSY);
    EQ(loom_owner_finish_probe(&o,TOKEN,103,LOOM_OK),LOOM_OK);
    EQ(o.state,LOOM_OWNER_READY); EQ(loom_owner_capabilities(&o),CAPS);
    UNCHANGED(o,loom_owner_begin_probe(&o,TOKEN,LOOM_TEST_UI_TOUCH_READY,104,10),LOOM_DUPLICATE);
}
static void probe_receipt_owner(void)
{
    loom_owner_t o = probing();
    UNCHANGED(o,loom_owner_finish_probe(&o,7,103,LOOM_OK),LOOM_INVALID);
    UNCHANGED(o,loom_owner_poll(&o,7,120),LOOM_INVALID);
    o = ready(); UNCHANGED(o,loom_owner_begin_probe(&o,7,LOOM_TEST_UI_TOUCH_READY,102,10),LOOM_INVALID);
}
static void probe_failure_cleanup(void)
{
    loom_owner_t o = probing(); EQ(loom_owner_finish_probe(&o,TOKEN,103,LOOM_UNSUPPORTED),LOOM_UNSUPPORTED);
    EQ(o.state,LOOM_OWNER_NEEDS_CLEANUP); EQ(loom_owner_capabilities(&o),0);
}
static void probe_timeout_receipt(void)
{
    loom_owner_t o = probing(); EQ(loom_owner_finish_probe(&o,TOKEN,112,LOOM_OK),LOOM_EXPIRED);
    EQ(o.result,LOOM_EXPIRED); EQ(loom_owner_capabilities(&o),0);
}
static void probe_poll_then_late(void)
{
    loom_owner_t o = probing(); EQ(loom_owner_poll(&o,TOKEN,113),LOOM_EXPIRED);
    UNCHANGED(o,loom_owner_finish_probe(&o,TOKEN,114,LOOM_OK),LOOM_NOT_READY);
    UNCHANGED(o,loom_owner_poll(&o,TOKEN,114),LOOM_NOT_READY);
}
static void probe_clock_rollback(void)
{
    loom_owner_t o = probing(); EQ(loom_owner_poll(&o,TOKEN,105),LOOM_OK);
    EQ(loom_owner_finish_probe(&o,TOKEN,104,LOOM_OK),LOOM_FAILED);
    EQ(o.state,LOOM_OWNER_NEEDS_CLEANUP);
    o = ready(); EQ(loom_owner_begin_probe(&o,TOKEN,LOOM_TEST_UI_TOUCH_READY,100,10),LOOM_FAILED);
    assert(!o.probe_attempted); EQ(loom_owner_capabilities(&o),0);
    o = ready(); EQ(loom_owner_poll(&o,TOKEN,100),LOOM_FAILED);
    EQ(o.state,LOOM_OWNER_NEEDS_CLEANUP);
}
static void cleanup_success_terminal(void)
{
    loom_owner_t o = ready(); EQ(loom_owner_begin_cleanup(&o,TOKEN,true),LOOM_OK);
    EQ(o.state,LOOM_OWNER_CLEANING); EQ(loom_owner_capabilities(&o),0);
    EQ(loom_owner_finish_cleanup(&o,TOKEN,LOOM_OK),LOOM_OK); EQ(o.state,LOOM_OWNER_CLOSED);
    UNCHANGED(o,loom_owner_bind(&o,TOKEN),LOOM_DUPLICATE);
    UNCHANGED(o,loom_owner_begin_init(&o,TOKEN,200,10),LOOM_DUPLICATE);
    UNCHANGED(o,loom_owner_begin_cleanup(&o,TOKEN,true),LOOM_NOT_READY);
}
static void cleanup_failure_quarantine(void)
{
    loom_owner_t o = probing(); EQ(loom_owner_poll(&o,TOKEN,112),LOOM_EXPIRED);
    EQ(loom_owner_begin_cleanup(&o,TOKEN,true),LOOM_OK);
    EQ(loom_owner_finish_cleanup(&o,TOKEN,LOOM_FAILED),LOOM_FAILED);
    EQ(o.state,LOOM_OWNER_QUARANTINED); EQ(o.result,LOOM_EXPIRED); EQ(o.cleanup_result,LOOM_FAILED);
    UNCHANGED(o,loom_owner_finish_cleanup(&o,TOKEN,LOOM_OK),LOOM_NOT_READY);
    UNCHANGED(o,loom_owner_begin_cleanup(&o,TOKEN,true),LOOM_NOT_READY);
    UNCHANGED(o,loom_owner_bind(&o,7),LOOM_DUPLICATE);
}
static void cleanup_owner_and_order(void)
{
    loom_owner_t o = probing();
    UNCHANGED(o,loom_owner_begin_cleanup(&o,TOKEN,true),LOOM_NOT_READY);
    o = ready(); UNCHANGED(o,loom_owner_finish_cleanup(&o,TOKEN,LOOM_OK),LOOM_NOT_READY);
    UNCHANGED(o,loom_owner_begin_cleanup(&o,7,true),LOOM_INVALID);
    UNCHANGED(o,loom_owner_begin_cleanup(&o,TOKEN,false),LOOM_BUSY);
    EQ(loom_owner_begin_cleanup(&o,TOKEN,true),LOOM_OK);
    UNCHANGED(o,loom_owner_finish_cleanup(&o,7,LOOM_OK),LOOM_INVALID);
    o = initializing(); EQ(loom_owner_poll(&o,TOKEN,110),LOOM_EXPIRED);
    UNCHANGED(o,loom_owner_begin_cleanup(&o,TOKEN,false),LOOM_BUSY);
    EQ(loom_owner_begin_cleanup(&o,TOKEN,true),LOOM_OK);
    EQ(loom_owner_finish_cleanup(&o,TOKEN,LOOM_OK),LOOM_OK); EQ(o.result,LOOM_EXPIRED);
}
static void invalid_receipts_no_mutation(void)
{
    EQ(loom_owner_begin_init(NULL,TOKEN,0,1),LOOM_INVALID);
    EQ(loom_owner_finish_init(NULL,TOKEN,0,LOOM_OK,CAPS),LOOM_INVALID);
    EQ(loom_owner_begin_probe(NULL,TOKEN,2,0,1),LOOM_INVALID);
    EQ(loom_owner_finish_probe(NULL,TOKEN,0,LOOM_OK),LOOM_INVALID);
    EQ(loom_owner_poll(NULL,TOKEN,0),LOOM_INVALID);
    EQ(loom_owner_begin_cleanup(NULL,TOKEN,true),LOOM_INVALID);
    EQ(loom_owner_finish_cleanup(NULL,TOKEN,LOOM_OK),LOOM_INVALID);
    loom_owner_t o = initializing();
    UNCHANGED(o,loom_owner_finish_init(&o,TOKEN,101,-1,CAPS),LOOM_INVALID);
    UNCHANGED(o,loom_owner_finish_init(&o,TOKEN,101,8,CAPS),LOOM_INVALID);
    o = probing(); UNCHANGED(o,loom_owner_finish_probe(&o,TOKEN,103,8),LOOM_INVALID);
    o = ready(); EQ(loom_owner_begin_cleanup(&o,TOKEN,true),LOOM_OK);
    UNCHANGED(o,loom_owner_finish_cleanup(&o,TOKEN,-1),LOOM_INVALID);
}
static void runtime_never_verified(void)
{
    assert(!loom_owner_runtime_verified(NULL)); EQ(loom_owner_capabilities(NULL),0);
    loom_owner_t o = {0}; assert(!loom_owner_runtime_verified(&o));
    o = ready(); assert(!loom_owner_runtime_verified(&o));
    o = probing(); EQ(loom_owner_finish_probe(&o,TOKEN,103,LOOM_OK),LOOM_OK);
    assert(!loom_owner_runtime_verified(&o));
    EQ(loom_owner_begin_cleanup(&o,TOKEN,true),LOOM_OK);
    EQ(loom_owner_finish_cleanup(&o,TOKEN,LOOM_OK),LOOM_OK);
    assert(!loom_owner_runtime_verified(&o));
}

int main(void)
{
    unsigned count = 0;
#define RUN(name) do { name(); ++count; puts("PASS " #name); } while (0)
    RUN(bind_validation); RUN(bind_once_and_owner); RUN(init_invalid_budget);
    RUN(init_once_busy); RUN(init_owner_receipt); RUN(init_success_caps);
    RUN(init_missing_or_unknown_caps); RUN(init_failure_cleanup); RUN(init_deadline_boundary);
    RUN(init_clock_rollback); RUN(init_poll_timeout); RUN(probe_requires_ready);
    RUN(probe_fixed_test); RUN(probe_once); RUN(probe_receipt_owner);
    RUN(probe_failure_cleanup); RUN(probe_timeout_receipt); RUN(probe_poll_then_late);
    RUN(probe_clock_rollback); RUN(cleanup_success_terminal); RUN(cleanup_failure_quarantine);
    RUN(cleanup_owner_and_order); RUN(invalid_receipts_no_mutation); RUN(runtime_never_verified);
    printf("%u behavioral scenarios passed; pure owner policy, DEVICE0\n",count);
    return 0;
}
