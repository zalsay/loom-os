#include "sync_exit.h"
#include <assert.h>
#include <pthread.h>
#include <stdio.h>
#include <string.h>

typedef struct fixture fixture;
typedef fixture lua_State;
typedef void (*cap_lua_exit_cleanup_fn_t)(lua_State *);
typedef struct { fixture *owner; } fake_job;
struct fixture {
    pthread_mutex_t gate, registry;
    pthread_cond_t cond;
    tb_binding binding;
    sx_exit exit;
    sx_activation raw, lvgl;
    sx_proof full;
    uint64_t now;
    fake_job job;
    int exec, output, cleanup_error, seen_error, terminal_result, x;
    size_t deliveries, last_count, order_len;
    char order[24];
    bool wait_in_callback, entered, proceed, pause_before_invoke;
    lo_status worker_result;
};
static const lh_key first = {21, 42, 51}, next = {21, 43, 52};
static _Thread_local fixture *on_unlock;

static void lock(void *m) { assert(pthread_mutex_lock(m) == 0); }
static void hold(fixture *f) {
    lock(&f->gate);
    f->entered = true;
    assert(pthread_cond_broadcast(&f->cond) == 0);
    while (!f->proceed) assert(pthread_cond_wait(&f->cond, &f->gate) == 0);
    assert(pthread_mutex_unlock(&f->gate) == 0);
}
static void unlock(void *m) {
    assert(pthread_mutex_unlock(m) == 0);
    if (on_unlock) {
        fixture *const f = on_unlock;
        on_unlock = NULL;
        hold(f);
    }
}
static uint64_t clock_read(void *clock) { return ((fixture *)clock)->now; }
static void mark(fixture *f, char c) {
    assert(f->order_len + 1 < sizeof(f->order));
    f->order[f->order_len++] = c;
    f->order[f->order_len] = '\0';
}
static void cap_lua_hw_bind(lua_State *L, void *p) { assert(!p); mark(L, 'H'); }
typedef void (*fake_lua_hook)(void);
static void lua_sethook(lua_State *L, fake_lua_hook hook, int mask, int count) {
    assert(!hook && !mask && !count);
    mark(L, 'U');
}
static void lua_close(lua_State *L) { mark(L, 'V'); }
static void legacy_hook(lua_State *L) {
    mark(L, 'C');
    L->seen_error = L->cleanup_error; /* void ABI cannot propagate this error */
}
static size_t cap_lua_get_exit_cleanup_count(void) { return 1; }
static cap_lua_exit_cleanup_fn_t cap_lua_get_exit_cleanup(size_t i) {
    assert(i == 0);
    return legacy_hook;
}
#include "legacy_hooks.inc"
static void legacy_tail(lua_State *L) {
#include "legacy_tail.inc"
}

static sx_capsule capsule(fixture *f) { return (sx_capsule){f, &f->exec, &f->job, &f->output}; }
static void disarm(void *vm) { cap_lua_hw_bind(vm, NULL); lua_sethook(vm, NULL, 0, 0); }
static int cleanup(sx_capsule live) {
    fixture *f = live.vm;
    assert(live.exec == &f->exec && live.job == &f->job && live.output == &f->output);
    assert(sx_stop(&f->exit, first, 1, 400) == SX_BUSY);
    assert(sx_advance(&f->exit, first, &f->full) == SX_BUSY);
    mark(f, 'C');
    f->seen_error = f->cleanup_error;
    return f->cleanup_error;
}
static void vm_close(void *vm) {
    fixture *f = vm;
    assert(f->binding.phase == TB_OBSERVER_DONE && f->binding.retained == f);
    assert(sx_advance(&f->exit, first, &f->full) == SX_BUSY);
    lua_close(vm);
}
static void complete(sx_capsule closed, int execution_result) {
    fixture *f = ((fake_job *)closed.job)->owner;
    assert(!closed.vm && closed.exec == &f->exec && closed.output == &f->output);
    assert(f->exit.phase == SX_CLOSED && f->binding.phase == TB_EMPTY);
    f->terminal_result = execution_result;
    mark(f, 'P');
}
static const sx_ops ops = {disarm, cleanup, vm_close, complete};

static void touched(void *ctx, const void *snapshot) {
    fixture *f = ctx;
    if (f->wait_in_callback) hold(f);
    const tb_snapshot *s = snapshot;
    ++f->deliveries;
    f->last_count = s->count;
    f->x = s->count ? s->points[0].x : 0;
}
static void init(fixture *f) {
    assert(pthread_mutex_init(&f->gate, NULL) == 0);
    assert(pthread_mutex_init(&f->registry, NULL) == 0);
    assert(pthread_cond_init(&f->cond, NULL) == 0);
    f->job.owner = f;
    f->now = 20;
    assert(tb_init(&f->binding, lock, unlock, &f->registry, clock_read, f) == TB_OK);
    assert(sx_bind(&f->exit, &f->binding, first, capsule(f), ops, touched, f) == SX_OK);
    assert(sx_source(&f->exit, SX_RAW, &f->raw)==SX_OK);
    assert(sx_source(&f->exit, SX_LVGL, &f->lvgl)==SX_OK);
    f->full = (sx_proof){first,f->raw.source.generation,SX_EXTERNAL_ALL};
}
static void destroy(fixture *f) {
    assert(pthread_cond_destroy(&f->cond) == 0);
    assert(pthread_mutex_destroy(&f->gate) == 0);
    assert(pthread_mutex_destroy(&f->registry) == 0);
}
static void stop(fixture *f) { assert(sx_stop(&f->exit, first, -19, 100) == SX_OK); }
static void blocked(fixture *f, lh_failure stage, int error) {
    lh_view view;
    assert(lh_read(&f->exit.handoff, first, &view) == LH_OK);
    assert(view.phase == LH_QUARANTINED && view.failure_stage == stage);
    assert(view.execution_result == -19 && view.handoff_error == error);
    assert(!view.resources_released && !view.vm_close_claimed);
    assert(f->exit.phase == SX_QUARANTINED && f->exit.live.vm == f);
    assert(f->exit.live.exec == &f->exec && f->exit.live.job == &f->job && f->exit.live.output == &f->output);
    assert(f->binding.retained == f && f->binding.phase != TB_EMPTY);
    assert(sx_advance(&f->exit, first, &f->full) == SX_BLOCKED);
    assert(!strchr(f->order,'V') && !strchr(f->order,'P'));
}
static void closed(fixture *f) {
    assert(!strcmp(f->order, "HUCVP") && f->terminal_result == -19);
    assert(!f->exit.live.vm && !f->exit.live.exec && !f->exit.live.job && !f->exit.live.output);
    assert(sx_advance(&f->exit, first, &f->full) == SX_BUSY);
    assert(lh_take_vm_close(&f->exit.handoff, first) == LH_ALREADY);
}
static const tb_snapshot sample = {.count=1,.points={{1,23,68}}};
static const tb_snapshot empty = {0};
static void *worker(void *context) {
    fixture *f = context;
    if (f->pause_before_invoke) on_unlock = f;
    f->worker_result = sx_notify(f->raw, &sample);
    return NULL;
}
static pthread_t start_worker(fixture *f) {
    pthread_t t;
    assert(pthread_create(&t,NULL,worker,f) == 0);
    lock(&f->gate);
    while (!f->entered) assert(pthread_cond_wait(&f->cond,&f->gate) == 0);
    unlock(&f->gate);
    return t;
}
static void release_and_join(fixture *f,pthread_t t) {
    lock(&f->gate);
    f->proceed = true;
    assert(pthread_cond_broadcast(&f->cond) == 0);
    unlock(&f->gate);
    assert(pthread_join(t,NULL) == 0);
}

static void legacy_void_failure_still_closes(void) {
    fixture f = {.cleanup_error=-81};
    legacy_tail(&f);
    assert(f.seen_error == -81 && !strcmp(f.order,"HUCV"));
}
static void raw_lvgl_tokens_survive_slot_reuse(void) {
    fixture f = {0};
    sx_exit replacement = {0};
    sx_activation fresh = {0};
    init(&f);
    assert(sx_notify(f.raw,&empty) == LO_OK && f.deliveries == 1 && f.last_count == 0);
    assert(sx_notify(f.lvgl,&sample) == LO_OK && f.deliveries == 2 && f.x == 23);
    stop(&f);
    assert(sx_notify(f.raw,&empty) == LO_BLOCKED);
    assert(sx_advance(&f.exit,first,&f.full) == SX_OK);
    closed(&f);
    assert(sx_bind(&replacement,&f.binding,next,capsule(&f),ops,touched,&f) == SX_OK);
    assert(sx_source(&replacement,SX_RAW,&fresh) == SX_OK);
    assert(fresh.source.generation != f.raw.source.generation);
    assert(sx_notify(f.raw,&sample) == LO_STALE && sx_notify(f.lvgl,&empty) == LO_STALE);
    assert(f.deliveries == 2);
    assert(sx_notify(fresh,&empty) == LO_OK && f.deliveries == 3 && f.last_count == 0);
    destroy(&f);
}
static void active_sync_callback_delays_close(void) {
    fixture f = {0};
    init(&f);
    f.wait_in_callback = true;
    pthread_t t = start_worker(&f);
    stop(&f);
    assert(sx_advance(&f.exit,first,NULL) == SX_WAIT && !f.order_len);
    assert(f.binding.phase == TB_DRAINING && f.binding.retained == &f);
    release_and_join(&f,t);
    assert(f.worker_result == LO_OK && f.deliveries == 1);
    assert(sx_advance(&f.exit,first,&f.full) == SX_OK);
    closed(&f);
    destroy(&f);
}
static void reserved_sync_callback_timeout_cancels(void) {
    fixture f = {0};
    init(&f);
    f.pause_before_invoke = true;
    pthread_t t = start_worker(&f);
    stop(&f);
    lo_state view;
    assert(lo_read(f.raw.source.registry,&view) == LO_OK && view.reserved == 1 && !view.running);
    assert(sx_advance(&f.exit,first,NULL) == SX_WAIT);
    f.now = 100;
    assert(sx_advance(&f.exit,first,NULL) == SX_BLOCKED);
    release_and_join(&f,t);
    assert(f.worker_result == LO_BLOCKED && !f.deliveries && !f.order_len);
    assert(lo_read(f.raw.source.registry,&view) == LO_OK && !view.reserved && !view.running);
    blocked(&f,LH_FAILED_DRAIN,TB_ERR_DEADLINE);
    destroy(&f);
}
static void partial_receipts_do_not_accumulate(void) {
    fixture f = {0};
    init(&f);
    stop(&f);
    sx_proof part = f.full;
    part.flags = SX_PRODUCERS_STOPPED;
    assert(sx_advance(&f.exit,first,&part) == SX_WAIT);
    assert(f.binding.phase == TB_OBSERVER_DONE);
    part.flags = SX_DETACH_FENCED | SX_OUTER_RETURNED;
    assert(sx_advance(&f.exit,first,&part) == SX_WAIT && !f.order_len);
    assert(sx_advance(&f.exit,first,&f.full) == SX_OK);
    closed(&f);
    destroy(&f);
}
static void wrong_proof_and_external_timeout(void) {
    fixture f = {0};
    init(&f);
    stop(&f);
    sx_proof wrong = f.full;
    ++wrong.activation;
    assert(sx_advance(&f.exit,first,&wrong) == SX_STALE);
    wrong = f.full;
    wrong.key = next;
    assert(sx_advance(&f.exit,first,&wrong) == SX_STALE);
    assert(sx_advance(&f.exit,first,NULL) == SX_WAIT && f.binding.phase == TB_OBSERVER_DONE);
    f.now = 100;
    assert(sx_advance(&f.exit,first,&f.full) == SX_BLOCKED && !f.order_len);
    blocked(&f,LH_FAILED_DRAIN,TB_ERR_DEADLINE);
    destroy(&f);
}
static void cleanup_error_retains_entire_capsule(void) {
    fixture f = {.cleanup_error=-81};
    init(&f);
    stop(&f);
    assert(sx_advance(&f.exit,first,&f.full) == SX_BLOCKED);
    assert(!strcmp(f.order,"HUC") && f.seen_error == -81);
    blocked(&f,LH_FAILED_CLEANUP,-81);
    sx_exit replacement = {0};
    assert(sx_bind(&replacement,&f.binding,next,capsule(&f),ops,touched,&f) == SX_BLOCKED);
    assert(!strcmp(f.order,"HUC"));
    destroy(&f);
}

static const struct { const char *name; void (*run)(void); } cases[] = {
    {"legacy_void_failure_still_closes", legacy_void_failure_still_closes},
    {"raw_lvgl_tokens_survive_slot_reuse", raw_lvgl_tokens_survive_slot_reuse},
    {"active_sync_callback_delays_close", active_sync_callback_delays_close},
    {"reserved_sync_callback_timeout_cancels", reserved_sync_callback_timeout_cancels},
    {"partial_receipts_do_not_accumulate", partial_receipts_do_not_accumulate},
    {"wrong_proof_and_external_timeout", wrong_proof_and_external_timeout},
    {"cleanup_error_retains_entire_capsule", cleanup_error_retains_entire_capsule},
};
int main(int argc,char **argv) {
    if (argc != 2) return 2;
    for (size_t i = 0; i < sizeof(cases)/sizeof(cases[0]); ++i) {
        if (strcmp(argv[1],cases[i].name)) continue;
        cases[i].run();
        printf("PASS %s\n",cases[i].name);
        return 0;
    }
    return 2;
}
