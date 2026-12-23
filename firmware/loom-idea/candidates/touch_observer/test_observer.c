#include "observer.h"

#include <assert.h>
#include <pthread.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

typedef struct {
    lo_observer observer;
    pthread_mutex_t mutex, gate;
    pthread_cond_t changed;
    uint64_t generation;
    bool entered, can_return;
    unsigned calls;
} fixture;

static const int sample = 10;
static void lock(void *ctx) { assert(pthread_mutex_lock(ctx) == 0); }
static void unlock(void *ctx) { assert(pthread_mutex_unlock(ctx) == 0); }
static void init(fixture *f)
{
    assert(pthread_mutex_init(&f->mutex, NULL) == 0);
    assert(pthread_mutex_init(&f->gate, NULL) == 0);
    assert(pthread_cond_init(&f->changed, NULL) == 0);
    assert(lo_init(&f->observer, lock, unlock, &f->mutex) == LO_OK);
}
static void done(fixture *f)
{
    assert(pthread_cond_destroy(&f->changed) == 0);
    assert(pthread_mutex_destroy(&f->gate) == 0);
    assert(pthread_mutex_destroy(&f->mutex) == 0);
}
static void observe(void *ctx, const void *event)
{
    fixture *f = ctx;
    assert(event == &sample);
    ++f->calls;
}
static lo_state state(fixture *f, lo_phase phase, size_t reserved, size_t running)
{
    lo_state out;
    assert(lo_read(&f->observer, &out) == LO_OK);
    assert(out.phase == phase && out.reserved == reserved && out.running == running);
    return out;
}
static void install(fixture *f, lo_callback cb)
{
    assert(lo_install(&f->observer, cb, f, &f->generation) == LO_OK);
}
static lo_ticket reserve(fixture *f)
{
    lo_ticket ticket;
    assert(lo_reserve(&f->observer, f->generation, &ticket) == LO_OK);
    return ticket;
}
static void detach(fixture *f)
{
    assert(lo_detach(&f->observer, f->generation) == LO_OK);
}
static void reap(fixture *f)
{
    assert(lo_reap(&f->observer, f->generation) == LO_OK);
    state(f, LO_EMPTY, 0, 0);
}

static void reserved_before_detach(fixture *f)
{
    install(f, observe);
    lo_ticket queued = reserve(f), blocked = {0};
    detach(f);
    assert(lo_reserve(&f->observer, f->generation, &blocked) == LO_BLOCKED);
    assert(lo_reap(&f->observer, f->generation) == LO_PENDING);
    state(f, LO_DRAINING, 1, 0);
    assert(lo_invoke(&f->observer, queued, &sample) == LO_OK && f->calls == 1);
    reap(f);
    assert(lo_invoke(&f->observer, queued, &sample) == LO_STALE);
}

static void blocked_callback(void *ctx, const void *event)
{
    fixture *f = ctx;
    assert(event == &sample);
    lock(&f->gate);
    f->entered = true;
    assert(pthread_cond_signal(&f->changed) == 0);
    while (!f->can_return) assert(pthread_cond_wait(&f->changed, &f->gate) == 0);
    ++f->calls;
    unlock(&f->gate);
}
typedef struct { fixture *f; lo_ticket ticket; } delivery;
static void *invoke_thread(void *arg)
{
    delivery *d = arg;
    assert(lo_invoke(&d->f->observer, d->ticket, &sample) == LO_OK);
    return NULL;
}
static pthread_t start(delivery *d)
{
    pthread_t thread;
    assert(pthread_create(&thread, NULL, invoke_thread, d) == 0);
    fixture *f = d->f;
    lock(&f->gate);
    while (!f->entered) assert(pthread_cond_wait(&f->changed, &f->gate) == 0);
    unlock(&f->gate);
    return thread;
}
static void finish(fixture *f, pthread_t thread)
{
    lock(&f->gate);
    f->can_return = true;
    assert(pthread_cond_signal(&f->changed) == 0);
    unlock(&f->gate);
    assert(pthread_join(thread, NULL) == 0 && f->calls == 1);
}

static void running_and_reserved(fixture *f)
{
    install(f, blocked_callback);
    delivery d = {f, reserve(f)};
    lo_ticket second = reserve(f);
    pthread_t thread = start(&d);
    detach(f);
    state(f, LO_DRAINING, 1, 1);
    assert(lo_reap(&f->observer, f->generation) == LO_PENDING);
    assert(lo_invoke(&f->observer, d.ticket, &sample) == LO_BUSY);
    assert(lo_cancel(&f->observer, d.ticket) == LO_BUSY);
    finish(f, thread);
    assert(lo_reap(&f->observer, f->generation) == LO_PENDING);
    state(f, LO_DRAINING, 1, 0);
    assert(lo_cancel(&f->observer, second) == LO_OK);
    reap(f);
}

static void timeout_stays_quarantined(fixture *f)
{
    install(f, blocked_callback);
    delivery d = {f, reserve(f)};
    lo_ticket second = reserve(f), blocked;
    pthread_t thread = start(&d);
    detach(f);
    assert(lo_reap(&f->observer, f->generation) == LO_PENDING);
    assert(lo_quarantine(&f->observer, f->generation, 77) == LO_OK);
    assert(lo_quarantine(&f->observer, f->generation, 99) == LO_BLOCKED);
    assert(lo_invoke(&f->observer, second, &sample) == LO_BLOCKED);
    assert(lo_reserve(&f->observer, f->generation, &blocked) == LO_BLOCKED);
    assert(state(f, LO_QUARANTINED, 1, 1).first_error == 77);
    finish(f, thread);
    assert(lo_cancel(&f->observer, second) == LO_OK);
    assert(state(f, LO_QUARANTINED, 0, 0).first_error == 77);
    assert(lo_reap(&f->observer, f->generation) == LO_BLOCKED);
    uint64_t replacement = 0;
    assert(lo_install(&f->observer, observe, f, &replacement) == LO_BLOCKED && replacement == 0);
    /* Joined, so this fixture may inspect its private storage. Production cannot free it here. */
    assert(f->observer.callback_context == f && f->observer.callback == blocked_callback);
}

static void next_generation(fixture *f)
{
    install(f, observe);
    uint64_t old = f->generation;
    lo_ticket previous = reserve(f), ignored;
    detach(f);
    assert(lo_cancel(&f->observer, previous) == LO_OK);
    reap(f);
    install(f, observe);
    lo_ticket current = reserve(f);
    assert(f->generation == old + 1 && current.slot == previous.slot);
    assert(lo_reserve(&f->observer, old, &ignored) == LO_STALE);
    assert(lo_invoke(&f->observer, previous, &sample) == LO_STALE);
    assert(lo_cancel(&f->observer, previous) == LO_STALE);
    assert(lo_detach(&f->observer, old) == LO_STALE);
    assert(lo_quarantine(&f->observer, old, 1) == LO_STALE);
    assert(lo_invoke(&f->observer, current, &sample) == LO_OK && f->calls == 1);
    detach(f);
    reap(f);
}

static void same_generation_aba(fixture *f)
{
    install(f, observe);
    lo_ticket old = reserve(f);
    assert(lo_cancel(&f->observer, old) == LO_OK);
    lo_ticket current = reserve(f);
    assert(old.slot == current.slot && old.serial != current.serial && old.generation == current.generation);
    assert(lo_cancel(&f->observer, old) == LO_STALE);
    assert(lo_invoke(&f->observer, old, &sample) == LO_STALE);
    assert(lo_invoke(&f->observer, current, &sample) == LO_OK);
    assert(lo_invoke(&f->observer, current, &sample) == LO_STALE && f->calls == 1);
    detach(f);
    reap(f);
}

static void wrong_owner(fixture *f)
{
    fixture other = {0};
    init(&other);
    install(f, observe);
    install(&other, observe);
    lo_ticket a = reserve(f), b = reserve(&other);
    assert(a.slot == b.slot && a.generation == b.generation && a.serial == b.serial);
    assert(lo_invoke(&other.observer, a, &sample) == LO_STALE);
    assert(lo_cancel(&f->observer, b) == LO_STALE);
    assert(lo_invoke(&f->observer, a, &sample) == LO_OK && f->calls == 1);
    assert(lo_invoke(&other.observer, b, &sample) == LO_OK && other.calls == 1);
    detach(f);
    detach(&other);
    reap(f);
    reap(&other);
    done(&other);
}

static void capacity_is_bounded(fixture *f)
{
    install(f, observe);
    lo_ticket tickets[LOOM_OBSERVER_CAPACITY], extra = {0};
    for (size_t i = 0; i < LOOM_OBSERVER_CAPACITY; ++i) tickets[i] = reserve(f);
    assert(lo_reserve(&f->observer, f->generation, &extra) == LO_FULL && extra.owner == NULL);
    state(f, LO_OPEN, LOOM_OBSERVER_CAPACITY, 0);
    detach(f);
    for (size_t i = 0; i < LOOM_OBSERVER_CAPACITY; ++i) {
        assert(lo_invoke(&f->observer, tickets[i], &sample) == LO_OK);
    }
    assert(f->calls == LOOM_OBSERVER_CAPACITY);
    reap(f);
}

static void counters_never_wrap(fixture *f)
{
    /* Seed the boundary before any sharing; not a production API. */
    f->observer.generation = UINT64_MAX - 1;
    f->observer.last_serial = UINT64_MAX - 1;
    install(f, observe);
    lo_ticket last = reserve(f), denied = {0};
    assert(last.generation == UINT64_MAX && last.serial == UINT64_MAX);
    assert(lo_reserve(&f->observer, f->generation, &denied) == LO_EXHAUSTED && denied.owner == NULL);
    assert(lo_cancel(&f->observer, last) == LO_OK);
    detach(f);
    reap(f);
    uint64_t unchanged = 42;
    assert(lo_install(&f->observer, observe, f, &unchanged) == LO_EXHAUSTED && unchanged == 42);
}

static void owner_callback(void *ctx, const void *event)
{
    fixture *f = ctx;
    observe(ctx, event);
    detach(f); /* callback is running on the lifecycle owner's thread here */
    assert(lo_reap(&f->observer, f->generation) == LO_PENDING);
    state(f, LO_DRAINING, 0, 1);
}
static void callback_never_waits_for_itself(fixture *f)
{
    install(f, owner_callback);
    lo_ticket ticket = reserve(f);
    assert(lo_invoke(&f->observer, ticket, &sample) == LO_OK && f->calls == 1);
    reap(f);
}

static void bad_input_and_order(fixture *f)
{
    lo_ticket invalid = {0};
    lo_observer empty = {0};
    lo_state out;
    assert(lo_read(&empty, &out) == LO_INVALID && lo_read(&f->observer, NULL) == LO_INVALID);
    assert(lo_init(&f->observer, lock, unlock, &f->mutex) == LO_BUSY);
    assert(lo_install(&f->observer, NULL, f, &f->generation) == LO_INVALID);
    assert(lo_reserve(&f->observer, 0, &invalid) == LO_INVALID);
    install(f, observe);
    assert(lo_install(&f->observer, observe, f, &f->generation) == LO_BUSY);
    assert(lo_reap(&f->observer, f->generation) == LO_BUSY);
    assert(lo_quarantine(&f->observer, f->generation, 1) == LO_BUSY);
    assert(lo_invoke(&f->observer, invalid, &sample) == LO_INVALID);
    detach(f);
    assert(lo_quarantine(&f->observer, f->generation, 0) == LO_INVALID);
    reap(f);
    assert(lo_reap(&f->observer, f->generation) == LO_STALE);
}

int main(int argc, char **argv)
{
    assert(argc == 2);
    static const struct { const char *name; void (*test)(fixture *); } cases[] = {
        {"reserved_before_detach", reserved_before_detach},
        {"running_and_reserved", running_and_reserved},
        {"timeout_stays_quarantined", timeout_stays_quarantined},
        {"next_generation", next_generation},
        {"same_generation_aba", same_generation_aba},
        {"wrong_owner", wrong_owner},
        {"capacity_is_bounded", capacity_is_bounded},
        {"counters_never_wrap", counters_never_wrap},
        {"callback_never_waits_for_itself", callback_never_waits_for_itself},
        {"bad_input_and_order", bad_input_and_order},
    };
    for (size_t i = 0; i < sizeof(cases)/sizeof(cases[0]); ++i) {
        if (strcmp(argv[1], cases[i].name) == 0) {
            fixture f = {0};
            init(&f);
            cases[i].test(&f);
            done(&f);
            printf("PASS %s\n", argv[1]);
            return 0;
        }
    }
    return 2;
}
