#include "binding.h"
#include <assert.h>
#include <pthread.h>
#include <stdio.h>
#include <string.h>

typedef struct {
    pthread_mutex_t registry, gate;
    pthread_cond_t cond;
    tb_binding binding;
    lh_handoff handoff;
    tb_source source;
    tb_item item;
    tb_snapshot snapshot;
    uint64_t now, step;
    int calls, x;
    bool queued, reject, hold_push, hold_cb, entered, proceed;
    lo_status result;
} fixture;

static const lh_key key = {71, 7, 40}, next = {71, 8, 41};
static void lock(void *p) { assert(pthread_mutex_lock(p) == 0); }
static void unlock(void *p) { assert(pthread_mutex_unlock(p) == 0); }
static uint64_t clock_read(void *p) {
    fixture *f = p;
    const uint64_t sample = f->now;
    f->now += f->step;
    return sample;
}
static void hold(fixture *f) {
    lock(&f->gate);
    f->entered = true;
    assert(pthread_cond_broadcast(&f->cond) == 0);
    while (!f->proceed) assert(pthread_cond_wait(&f->cond, &f->gate) == 0);
    unlock(&f->gate);
}
static void wait_enter(fixture *f) {
    lock(&f->gate);
    while (!f->entered) assert(pthread_cond_wait(&f->cond, &f->gate) == 0);
    unlock(&f->gate);
}
static void proceed(fixture *f) {
    lock(&f->gate);
    f->proceed = true;
    assert(pthread_cond_broadcast(&f->cond) == 0);
    unlock(&f->gate);
}
static void observed(void *p, const void *event) {
    fixture *f = p;
    const tb_snapshot *snap = event;
    assert(snap->count == 1);
    if (f->hold_cb) hold(f);
    ++f->calls;
    f->x = snap->points[0].x;
}
static bool enqueue(void *p, tb_item item) {
    fixture *f = p;
    if (f->hold_push) hold(f);
    if (f->reject || f->queued) return false;
    f->item = item;
    f->queued = true;
    return true;
}
static void init(fixture *f) {
    assert(pthread_mutex_init(&f->registry, NULL) == 0);
    assert(pthread_mutex_init(&f->gate, NULL) == 0);
    assert(pthread_cond_init(&f->cond, NULL) == 0);
    assert(tb_init(&f->binding, lock, unlock, &f->registry, clock_read, f) == TB_OK);
    assert(lh_init(&f->handoff, key) == LH_OK);
    assert(tb_bind(&f->binding, &f->handoff, key, observed, f, &f->source) == TB_OK);
    f->now = 100;
    f->snapshot = (tb_snapshot){.count=1, .points={{3, 19, 27}}};
}
static void fini(fixture *f) {
    /* Only after all workers are joined. Teardown of a private test fixture
     * is not a recovery mechanism for a quarantined production binding. */
    assert(pthread_cond_destroy(&f->cond) == 0);
    assert(pthread_mutex_destroy(&f->gate) == 0);
    assert(pthread_mutex_destroy(&f->registry) == 0);
}
static void stop(fixture *f, uint64_t deadline) {
    assert(lh_note_stopped(&f->handoff, key, -17) == LH_OK);
    assert(tb_begin(&f->binding, key, deadline) == TB_OK);
}
static lo_status publish(fixture *f) { return tb_publish(f->source, &f->snapshot, enqueue, f); }
static void *push_worker(void *p) {
    fixture *f = p;
    f->result = publish(f);
    return NULL;
}
static void *delivery_worker(void *p) {
    fixture *f = p;
    f->result = tb_deliver(f->source.registry, &f->item);
    return NULL;
}
static void only_observer(fixture *f) {
    lh_view view;
    assert(lh_read(&f->handoff, key, &view) == LH_OK);
    assert(view.phase == LH_WAIT_DRAIN && view.execution_result == -17);
    assert(!view.resources_released && !view.vm_close_claimed);
    assert(lh_take_vm_close(&f->handoff, key) == LH_PENDING);
    void *ctx = NULL;
    assert(tb_take_observer_context(&f->binding, next, &ctx) == TB_STALE && ctx == NULL);
    assert(tb_take_observer_context(&f->binding, key, &ctx) == TB_OK && ctx == f);
    ctx = NULL;
    assert(tb_take_observer_context(&f->binding, key, &ctx) == TB_STALE && ctx == NULL);
}
static void isolated(fixture *f, int error) {
    lh_view view;
    assert(lh_read(&f->handoff, key, &view) == LH_OK);
    assert(view.phase == LH_QUARANTINED && view.execution_result == -17);
    assert(view.failure_stage == LH_FAILED_DRAIN && view.handoff_error == error);
    assert(!view.resources_released && !view.vm_close_claimed);
    assert(lh_take_vm_close(&f->handoff, key) == LH_BLOCKED);
    assert(f->binding.retained == f && f->binding.first_error == error);
    assert(tb_poll(&f->binding, key) == TB_ISOLATED);
    void *ctx = NULL;
    assert(tb_take_observer_context(&f->binding, key, &ctx) == TB_ISOLATED && ctx == NULL);
    lh_handoff replacement = {0};
    tb_source out = {0};
    assert(lh_init(&replacement, next) == LH_OK);
    assert(tb_bind(&f->binding, &replacement, next, observed, f, &out) == TB_ISOLATED && !out.registry);
}
static void enqueue_snapshot_before_detach(void) {
    fixture f = {0};
    init(&f);
    assert(publish(&f) == LO_OK);
    f.snapshot.points[0].x = 82;
    stop(&f, 120);
    assert(publish(&f) == LO_BLOCKED);
    assert(tb_poll(&f.binding, key) == TB_PENDING);
    assert(tb_deliver(f.source.registry, &f.item) == LO_OK && f.calls == 1 && f.x == 19);
    assert(tb_deliver(f.source.registry, &f.item) == LO_STALE);
    assert(tb_poll(&f.binding, key) == TB_OK);
    only_observer(&f);
    fini(&f);
}
static void late_source_first_publish(void) {
    fixture f = {0};
    lh_handoff fresh = {0};
    init(&f);
    tb_source old = f.source;
    stop(&f, 120);
    assert(tb_poll(&f.binding, key) == TB_OK);
    only_observer(&f);
    assert(lh_init(&fresh, next) == LH_OK);
    assert(tb_bind(&f.binding, &fresh, next, observed, &f, &f.source) == TB_OK);
    assert(f.source.generation != old.generation);
    assert(tb_publish(old, &f.snapshot, enqueue, &f) == LO_STALE && !f.queued);
    assert(tb_poll(&f.binding, key) == TB_STALE);
    assert(publish(&f) == LO_OK && tb_deliver(f.source.registry, &f.item) == LO_OK && f.calls == 1);
    assert(lh_note_stopped(&fresh, next, 0) == LH_OK);
    assert(tb_begin(&f.binding, next, 120) == TB_OK && tb_poll(&f.binding, next) == TB_OK);
    void *out = NULL;
    assert(tb_take_observer_context(&f.binding, next, &out) == TB_OK && out == &f);
    fini(&f);
}
static void queue_refusal_cancels_interlock(void) {
    fixture f = {0};
    init(&f);
    f.hold_push = f.reject = true;
    pthread_t t;
    assert(pthread_create(&t, NULL, push_worker, &f) == 0);
    wait_enter(&f);
    stop(&f, 120);
    assert(tb_poll(&f.binding, key) == TB_PENDING);
    void *out = NULL;
    assert(tb_take_observer_context(&f.binding, key, &out) == TB_PENDING && out == NULL);
    proceed(&f);
    assert(pthread_join(t, NULL) == 0);
    assert(f.result == LO_FULL && !f.queued && f.calls == 0);
    assert(tb_poll(&f.binding, key) == TB_OK);
    only_observer(&f);
    fini(&f);
}
static void running_and_queued_timeout(void) {
    fixture f = {0};
    init(&f);
    assert(publish(&f) == LO_OK);
    const tb_item first = f.item;
    f.queued = false;
    assert(publish(&f) == LO_OK);
    const tb_item second = f.item;
    f.item = first;
    f.hold_cb = true;
    pthread_t t;
    assert(pthread_create(&t, NULL, delivery_worker, &f) == 0);
    wait_enter(&f);
    stop(&f, 120);
    f.now = 119;
    assert(tb_poll(&f.binding, key) == TB_PENDING);
    f.now = 120;
    assert(tb_poll(&f.binding, key) == TB_ISOLATED);
    assert(tb_deliver(f.source.registry, &second) == LO_BLOCKED);
    assert(tb_drop(f.source.registry, &second) == LO_OK);
    proceed(&f);
    assert(pthread_join(t, NULL) == 0);
    assert(f.result == LO_OK && f.calls == 1 && f.x == 19);
    lo_state observer;
    assert(lo_read(f.source.registry, &observer) == LO_OK);
    assert(observer.phase == LO_QUARANTINED && observer.reserved == 0 && observer.running == 0);
    isolated(&f, TB_ERR_DEADLINE);
    fini(&f);
}
static void exact_deadline_empty(void) {
    fixture f = {0};
    init(&f);
    stop(&f, 120);
    f.now = 120;
    assert(tb_poll(&f.binding, key) == TB_ISOLATED);
    isolated(&f, TB_ERR_DEADLINE);
    fini(&f);
}
static void deadline_crossed_during_reap(void) {
    fixture f = {0};
    init(&f);
    stop(&f, 120);
    f.now = 119;
    f.step = 1;
    assert(tb_poll(&f.binding, key) == TB_ISOLATED);
    lo_state observer;
    assert(lo_read(f.source.registry, &observer) == LO_OK && observer.phase == LO_EMPTY);
    assert(publish(&f) == LO_BLOCKED);
    isolated(&f, TB_ERR_DEADLINE);
    fini(&f);
}
static void clock_regression_fails_closed(void) {
    fixture f = {0};
    init(&f);
    stop(&f, 120);
    f.now = 99;
    assert(tb_poll(&f.binding, key) == TB_ISOLATED);
    f.now = 130;
    isolated(&f, TB_ERR_CLOCK);
    fini(&f);
}
static void owner_and_stop_prerequisite(void) {
    fixture f = {0};
    init(&f);
    assert(tb_begin(&f.binding, next, 120) == TB_STALE);
    assert(tb_begin(&f.binding, key, 120) == TB_BUSY);
    assert(tb_poll(&f.binding, key) == TB_BUSY);
    f.snapshot.count = TB_POINTS + 1;
    assert(publish(&f) == LO_INVALID && !f.queued);
    stop(&f, 120);
    assert(tb_poll(&f.binding, next) == TB_STALE);
    assert(tb_begin(&f.binding, key, 500) == TB_BUSY && f.binding.deadline == 120);
    assert(tb_poll(&f.binding, key) == TB_OK);
    only_observer(&f);
    fini(&f);
}

static const struct { const char *name; void (*run)(void); } cases[] = {
    {"enqueue_snapshot_before_detach", enqueue_snapshot_before_detach},
    {"late_source_first_publish", late_source_first_publish},
    {"queue_refusal_cancels_interlock", queue_refusal_cancels_interlock},
    {"running_and_queued_timeout", running_and_queued_timeout},
    {"exact_deadline_empty", exact_deadline_empty},
    {"deadline_crossed_during_reap", deadline_crossed_during_reap},
    {"clock_regression_fails_closed", clock_regression_fails_closed},
    {"owner_and_stop_prerequisite", owner_and_stop_prerequisite},
};
int main(int argc, char **argv) {
    if (argc != 2) return 2;
    for (size_t i = 0; i < sizeof(cases)/sizeof(cases[0]); ++i) {
        if (strcmp(argv[1], cases[i].name)) continue;
        cases[i].run();
        printf("PASS %s\n", cases[i].name);
        return 0;
    }
    return 2;
}
