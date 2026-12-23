#include "loom_display_publication.h"
#include <assert.h>
#include <pthread.h>
#include <sched.h>
#include <stdio.h>
#include <string.h>

static loom_pub_state_t state(uint32_t n)
{
    return (loom_pub_state_t){.producer=(uintptr_t)n * 16u, .generation=n, .phase=LOOM_PUB_ACTIVE,
        .operation_error=-(int)n, .cleanup_error=(int)n+1, .restore_error=-(int)n-2,
        .cleanup_step=n ^ 0x55u, .flags=n ^ 0xaau};
}
static void coherent(const loom_pub_view_t *v)
{
    assert(!(v->version & 1u));
    if (v->state.phase == LOOM_PUB_EMPTY) { assert(v->version == 0); return; }
    uint32_t n=v->state.generation;
    assert(n && v->state.producer == (uintptr_t)n*16u);
    assert(v->state.operation_error == -(int)n && v->state.cleanup_error == (int)n+1);
    assert(v->state.restore_error == -(int)n-2 && v->state.cleanup_step == (n ^ 0x55u));
    assert(v->state.flags == (n ^ 0xaau));
}
typedef struct { loom_display_publication_t pub; atomic_bool start; } concurrent_t;
static void wait_start(concurrent_t *c) { while (!atomic_load(&c->start)) sched_yield(); }
static void *writer(void *arg)
{
    concurrent_t *c=arg; wait_start(c);
    for (uint32_t i=1;i<=30000;i++) {
        loom_pub_state_t s=state(i);
        loom_pub_result_t r=loom_pub_publish(&c->pub,&s);
        assert(r==LOOM_PUB_OK || r==LOOM_PUB_CLOSED);
        if (r==LOOM_PUB_CLOSED) break;
    }
    return NULL;
}
static void *reader(void *arg)
{
    concurrent_t *c=arg; wait_start(c);
    for (unsigned i=0;i<60000;i++) {
        loom_pub_view_t v; loom_pub_result_t r=loom_pub_read(&c->pub,&v);
        assert(r==LOOM_PUB_OK || r==LOOM_PUB_BUSY);
        if (r==LOOM_PUB_OK) coherent(&v);
    }
    return NULL;
}
static void concurrency(bool close)
{
    concurrent_t c; assert(loom_pub_init(&c.pub)); atomic_init(&c.start,false);
    pthread_t threads[4];
    assert(!pthread_create(&threads[0],NULL,writer,&c));
    for (unsigned i=1;i<4;i++) assert(!pthread_create(&threads[i],NULL,reader,&c));
    atomic_store(&c.start,true);
    if (close) {
        loom_pub_close(&c.pub);
        for (unsigned i=0;i<20000;i++) {
            loom_pub_view_t v; loom_pub_result_t r=loom_pub_read(&c.pub,&v);
            assert(r==LOOM_PUB_BUSY || (r==LOOM_PUB_OK && v.terminal));
            assert(!loom_pub_validate(&c.pub,16,1));
        }
    }
    for (unsigned i=0;i<4;i++) assert(!pthread_join(threads[i],NULL));
    loom_pub_view_t v; assert(loom_pub_read(&c.pub,&v)==LOOM_PUB_OK); coherent(&v);
    if (close) {
        assert(v.terminal); loom_pub_state_t s=state(1);
        assert(loom_pub_publish(&c.pub,&s)==LOOM_PUB_CLOSED);
    } else assert(v.state.generation==30000 && !v.terminal);
}
int main(int argc,char **argv)
{
    assert(argc==2); const char *name=argv[1];
    loom_display_publication_t p; assert(loom_pub_init(&p));
    loom_pub_state_t s=state(7); loom_pub_view_t v={.version=123};
    if (!strcmp(name,"initial_empty")) {
        assert(loom_pub_read(&p,&v)==LOOM_PUB_OK && v.state.phase==LOOM_PUB_EMPTY && !v.terminal);
        assert(!loom_pub_validate(&p,112,7));
    } else if (!strcmp(name,"active_and_pending")) {
        assert(loom_pub_publish(&p,&s)==LOOM_PUB_OK && loom_pub_validate(&p,112,7));
        s.phase=LOOM_PUB_HANDOFF; assert(loom_pub_publish(&p,&s)==LOOM_PUB_OK);
        assert(!loom_pub_validate(&p,112,7));
    } else if (!strcmp(name,"wrong_tuple")) {
        assert(loom_pub_publish(&p,&s)==LOOM_PUB_OK);
        assert(!loom_pub_validate(&p,113,7) && !loom_pub_validate(&p,112,8));
        assert(!loom_pub_validate(&p,0,7) && !loom_pub_validate(&p,112,0));
    } else if (!strcmp(name,"invalid_arguments")) {
        assert(!loom_pub_init(NULL)); loom_pub_close(NULL);
        assert(loom_pub_publish(NULL,&s)==LOOM_PUB_INVALID && loom_pub_publish(&p,NULL)==LOOM_PUB_INVALID);
        assert(loom_pub_read(NULL,&v)==LOOM_PUB_INVALID && loom_pub_read(&p,NULL)==LOOM_PUB_INVALID);
        assert(!loom_pub_validate(NULL,1,1));
        s.phase=(loom_pub_phase_t)99; assert(loom_pub_publish(&p,&s)==LOOM_PUB_INVALID);
        s=state(1); s.generation=0; assert(loom_pub_publish(&p,&s)==LOOM_PUB_INVALID);
        s=state(1); s.producer=0; assert(loom_pub_publish(&p,&s)==LOOM_PUB_INVALID);
        s=state(1); s.phase=LOOM_PUB_EMPTY; assert(loom_pub_publish(&p,&s)==LOOM_PUB_INVALID);
        assert(loom_pub_read(&p,&v)==LOOM_PUB_OK && v.version==0);
    } else if (!strcmp(name,"fault_rejects")) {
        s.producer=0;s.generation=0;s.phase=LOOM_PUB_FAULT;
        assert(loom_pub_publish(&p,&s)==LOOM_PUB_OK && !loom_pub_validate(&p,112,7));
    } else if (!strcmp(name,"close_sticky")) {
        assert(loom_pub_publish(&p,&s)==LOOM_PUB_OK); loom_pub_close(&p); loom_pub_close(&p);
        assert(loom_pub_publish(&p,&s)==LOOM_PUB_CLOSED && !loom_pub_validate(&p,112,7));
        assert(loom_pub_read(&p,&v)==LOOM_PUB_OK && v.terminal && v.version==2);
    } else if (!strcmp(name,"writer_collision")) {
        assert(!atomic_flag_test_and_set(&p.writer));
        assert(loom_pub_publish(&p,&s)==LOOM_PUB_BUSY); atomic_flag_clear(&p.writer);
        assert(loom_pub_publish(&p,&s)==LOOM_PUB_OK);
    } else if (!strcmp(name,"reader_odd")) {
        atomic_store(&p.version,1);
        assert(loom_pub_read(&p,&v)==LOOM_PUB_BUSY && v.version==123);
        assert(!loom_pub_validate(&p,112,7));
    } else if (!strcmp(name,"coherent_errors")) {
        assert(loom_pub_publish(&p,&s)==LOOM_PUB_OK && loom_pub_read(&p,&v)==LOOM_PUB_OK);
        coherent(&v);
    } else if (!strcmp(name,"exhaustion")) {
        atomic_store(&p.version,UINT32_MAX-3u);
        assert(loom_pub_publish(&p,&s)==LOOM_PUB_OK);
        assert(loom_pub_publish(&p,&s)==LOOM_PUB_EXHAUSTED);
        assert(loom_pub_publish(&p,&s)==LOOM_PUB_CLOSED);
        assert(loom_pub_read(&p,&v)==LOOM_PUB_OK && v.terminal && v.version==UINT32_MAX-1u);
        assert(!loom_pub_validate(&p,112,7));
    } else if (!strcmp(name,"concurrent_snapshots")) concurrency(false);
    else if (!strcmp(name,"concurrent_close")) concurrency(true);
    else return 2;
    printf("PASS %s\n",name); return 0;
}
