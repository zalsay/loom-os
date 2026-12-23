#define _POSIX_C_SOURCE 200809L
#include "lifetime_model.h"
#include <assert.h>
#include <pthread.h>
#include <sched.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

typedef struct { int magic; atomic_uint touches; } resource;
typedef struct {
    lm_lifetime life;
    resource *res;
    int fail_step, calls, events[4];
    atomic_uint total;
} fixture;
typedef struct {
    pthread_mutex_t mutex;
    pthread_cond_t condition;
    unsigned entered;
    bool released;
} gate;

static void gate_init(gate *g)
{
    assert(pthread_mutex_init(&g->mutex, NULL) == 0);
    assert(pthread_cond_init(&g->condition, NULL) == 0);
    g->entered = 0; g->released = false;
}
static void arrive(gate *g)
{
    struct timespec end;
    assert(clock_gettime(CLOCK_REALTIME, &end) == 0); end.tv_sec += 5;
    assert(pthread_mutex_lock(&g->mutex) == 0);
    ++g->entered;
    assert(pthread_cond_broadcast(&g->condition) == 0);
    while (!g->released) assert(pthread_cond_timedwait(&g->condition, &g->mutex, &end) == 0);
    assert(pthread_mutex_unlock(&g->mutex) == 0);
}
static void await_entries(gate *g, unsigned n)
{
    struct timespec end;
    assert(clock_gettime(CLOCK_REALTIME, &end) == 0); end.tv_sec += 5;
    assert(pthread_mutex_lock(&g->mutex) == 0);
    while (g->entered < n) assert(pthread_cond_timedwait(&g->condition, &g->mutex, &end) == 0);
    assert(g->entered == n);
    assert(pthread_mutex_unlock(&g->mutex) == 0);
}
static void release_gate(gate *g)
{
    assert(pthread_mutex_lock(&g->mutex) == 0);
    g->released = true;
    assert(pthread_cond_broadcast(&g->condition) == 0);
    assert(pthread_mutex_unlock(&g->mutex) == 0);
}
static void gate_destroy(gate *g)
{
    assert(pthread_cond_destroy(&g->condition) == 0);
    assert(pthread_mutex_destroy(&g->mutex) == 0);
}
static int forbidden(void *res, void *arg)
{
    (void)res; (void)arg; assert(!"rejected visitor was executed"); return 0;
}
static void rejected(lm_lifetime *l, lm_result wanted)
{
    int out = -999;
    assert(lm_visit(l, forbidden, NULL, &out) == wanted && out == -999);
}
static int action(fixture *f, lm_step step)
{
    assert(lm_pending(&f->life) == 0 && f->calls == (int)step);
    rejected(&f->life, LM_CLOSED);
    assert(f->res && f->res->magic == 12345);
    f->events[f->calls++] = (int)step;
    if (f->fail_step == (int)step) return -100 - (int)step;
    if (step == LM_DESTROY) { free(f->res); f->res = NULL; }
    return 0;
}
static int quiesce(void *p) { return action(p, LM_QUIESCE); }
static int detach(void *p) { return action(p, LM_DETACH_FENCE); }
static int restore(void *p) { return action(p, LM_RESTORE); }
static int destroy(void *p) { return action(p, LM_DESTROY); }
static const lm_ops ops = { quiesce, detach, restore, destroy };
static void init(fixture *f)
{
    f->res = malloc(sizeof(*f->res)); assert(f->res);
    f->res->magic = 12345; atomic_init(&f->res->touches, 0);
    f->fail_step = -1; f->calls = 0; atomic_init(&f->total, 0);
    assert(lm_init(&f->life, f->res, f, &ops) == LM_OK);
}
static int read_resource(void *p, void *argument)
{
    resource *r = p; assert(r->magic == 12345);
    atomic_fetch_add(&r->touches, 1);
    if (argument) atomic_fetch_add(&((fixture *)argument)->total, 1);
    return 17;
}
static int paused_resource(void *p, void *argument)
{
    assert(((resource *)p)->magic == 12345);
    arrive(argument);
    assert(((resource *)p)->magic == 12345);
    return 31;
}
static void finish(fixture *f)
{
    for (int i = f->calls; i < 4; ++i) assert(lm_advance(&f->life) == LM_OK);
    assert(f->calls == 4 && !f->res && f->life.state == LM_DONE);
    assert(f->life.next_step == LM_FINISHED && lm_pending(&f->life) == 0);
    for (int i = 0; i < 4; ++i) assert(f->events[i] == i);
    assert(lm_advance(&f->life) == LM_CLOSED);
    rejected(&f->life, LM_CLOSED);
}
typedef struct { lm_lifetime *life; gate *pause; bool before; lm_result status; int out; } job;
static void *visit_thread(void *p)
{
    job *j = p;
    if (j->before) arrive(j->pause);
    j->status = lm_visit(j->life, j->before ? forbidden : paused_resource,
                         j->before ? NULL : j->pause, &j->out);
    return NULL;
}
static void invalid_arguments(void)
{
    fixture f; lm_ops missing = ops; missing.detach_fence = NULL;
    assert(lm_init(NULL, &f, &f, &ops) == LM_INVALID);
    assert(lm_init(&f.life, NULL, &f, &ops) == LM_INVALID);
    assert(lm_init(&f.life, &f, NULL, &ops) == LM_INVALID);
    assert(lm_init(&f.life, &f, &f, NULL) == LM_INVALID);
    assert(lm_init(&f.life, &f, &f, &missing) == LM_INVALID);
    init(&f); int out = -999;
    assert(lm_visit(NULL, forbidden, NULL, &out) == LM_INVALID);
    assert(lm_visit(&f.life, NULL, NULL, &out) == LM_INVALID);
    assert(lm_visit(&f.life, forbidden, NULL, NULL) == LM_INVALID);
    assert(out == -999 && lm_pending(&f.life) == 0);
    assert(lm_begin_close(NULL, 0) == LM_INVALID && lm_advance(NULL) == LM_INVALID);
    assert(lm_advance(&f.life) == LM_INVALID && f.calls == 0);
    assert(lm_begin_close(&f.life, 0) == LM_OK); finish(&f);
}
static void normal_order(void)
{
    fixture f; init(&f); int out = -999;
    assert(lm_visit(&f.life, read_resource, &f, &out) == LM_OK && out == 17);
    assert(atomic_load(&f.total) == 1 && lm_pending(&f.life) == 0);
    assert(lm_begin_close(&f.life, 0) == LM_OK); finish(&f);
    assert(!f.life.operation_error && !f.life.cleanup_error);
}
static void scheduled(bool before, unsigned n)
{
    fixture f; init(&f); gate g; gate_init(&g);
    pthread_t threads[LM_CAPACITY]; job jobs[LM_CAPACITY];
    for (unsigned i = 0; i < n; ++i) {
        jobs[i] = (job){ &f.life, &g, before, LM_INVALID, -999 };
        assert(pthread_create(&threads[i], NULL, visit_thread, &jobs[i]) == 0);
    }
    await_entries(&g, n);
    assert(lm_pending(&f.life) == (before ? 0u : n));
    if (n == LM_CAPACITY) rejected(&f.life, LM_BUSY);
    assert(lm_begin_close(&f.life, -71) == LM_OK);
    rejected(&f.life, LM_CLOSED);
    if (!before) assert(lm_advance(&f.life) == LM_BUSY && f.calls == 0 && f.res);
    else finish(&f); /* A delayed entry may still name the stable control block. */
    release_gate(&g);
    for (unsigned i = 0; i < n; ++i) {
        assert(pthread_join(threads[i], NULL) == 0);
        assert(jobs[i].status == (before ? LM_CLOSED : LM_OK));
        assert(jobs[i].out == (before ? -999 : 31));
    }
    assert(lm_pending(&f.life) == 0);
    if (!before) finish(&f);
    assert(f.life.operation_error == -71); gate_destroy(&g);
}
static void close_sticky(void)
{
    fixture f; init(&f);
    assert(lm_begin_close(&f.life, -71) == LM_OK);
    assert(lm_begin_close(&f.life, -99) == LM_CLOSED);
    assert(f.life.operation_error == -71); finish(&f);
    assert(lm_begin_close(&f.life, -23) == LM_CLOSED && f.life.operation_error == -71);
}
static int error_visitor(void *p, void *arg) { (void)arg; assert(((resource *)p)->magic == 12345); return -17; }
static void callback_error(void)
{
    fixture f; init(&f); int out = 0;
    assert(lm_visit(&f.life, error_visitor, NULL, &out) == LM_OK && out == -17);
    assert(lm_pending(&f.life) == 0);
    assert(lm_begin_close(&f.life, out) == LM_OK); finish(&f);
    assert(f.life.operation_error == -17 && !f.life.cleanup_error);
}
static void cleanup_failure(int step)
{
    fixture f; init(&f); f.fail_step = step;
    assert(lm_begin_close(&f.life, -71) == LM_OK);
    for (int i = 0; i < step; ++i) assert(lm_advance(&f.life) == LM_OK);
    assert(lm_advance(&f.life) == LM_FAILED);
    assert(f.life.state == LM_QUARANTINED && f.life.next_step == (lm_step)step);
    assert(f.life.operation_error == -71 && f.life.cleanup_error == -100-step);
    for (int i = 0; i < 3; ++i) {
        assert(lm_advance(&f.life) == LM_FAILED);
        assert(lm_begin_close(&f.life, -99) == LM_CLOSED);
        rejected(&f.life, LM_CLOSED);
    }
    assert(f.calls == step+1 && f.res && lm_pending(&f.life) == 0);
    assert(f.life.operation_error == -71 && f.life.cleanup_error == -100-step);
    /* Harness only: no producers exist; reclaim fixture, NOT a model retry. */
    free(f.res);
}
static void *stress_thread(void *p)
{
    fixture *f = p;
    for (unsigned i = 0; i < 10000; ++i) {
        int out = -999;
        lm_result r = lm_visit(&f->life, read_resource, f, &out);
        assert((r == LM_OK && out == 17) || ((r == LM_BUSY || r == LM_CLOSED) && out == -999));
    }
    return NULL;
}
static void stress_close(void)
{
    fixture f; init(&f); pthread_t threads[4];
    for (int i = 0; i < 4; ++i) assert(pthread_create(&threads[i], NULL, stress_thread, &f) == 0);
    while (atomic_load(&f.total) < 64) sched_yield();
    assert(lm_begin_close(&f.life, 0) == LM_OK);
    while (f.life.state == LM_DRAINING) {
        lm_result r = lm_advance(&f.life); assert(r == LM_BUSY || r == LM_OK); sched_yield();
    }
    for (int i = 0; i < 4; ++i) assert(pthread_join(threads[i], NULL) == 0);
    assert(f.life.state == LM_DONE && f.calls == 4 && !f.res && atomic_load(&f.total) >= 64);
    rejected(&f.life, LM_CLOSED);
}
int main(int argc, char **argv)
{
    assert(argc == 2); const char *n = argv[1];
    if (!strcmp(n, "invalid_arguments")) invalid_arguments();
    else if (!strcmp(n, "normal_order")) normal_order();
    else if (!strcmp(n, "late_entry")) scheduled(true, 1);
    else if (!strcmp(n, "inflight_close")) scheduled(false, 1);
    else if (!strcmp(n, "capacity_close")) scheduled(false, LM_CAPACITY);
    else if (!strcmp(n, "close_sticky")) close_sticky();
    else if (!strcmp(n, "callback_error")) callback_error();
    else if (!strcmp(n, "quiesce_failure")) cleanup_failure(LM_QUIESCE);
    else if (!strcmp(n, "detach_failure")) cleanup_failure(LM_DETACH_FENCE);
    else if (!strcmp(n, "restore_failure")) cleanup_failure(LM_RESTORE);
    else if (!strcmp(n, "destroy_failure")) cleanup_failure(LM_DESTROY);
    else if (!strcmp(n, "stress_close")) stress_close();
    else assert(!"unknown scenario");
    printf("PASS %s\n", n); return 0;
}
