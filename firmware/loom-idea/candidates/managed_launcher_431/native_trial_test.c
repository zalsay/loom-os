#include "native_trial.h"

#include <assert.h>
#include <pthread.h>
#include <stdio.h>

static int slot, other_slot, vm, other_vm, session, display, root, touch;
static const loom431_job_t job = {&slot, 7};
static const loom431_job_t reused = {&slot, 8};
static const loom418_owner_t owner = {&vm, &session, &display, &root, &touch, 9};
static const loom416_owner_t renderer = {&session, &display, &root, 9};
static const loom_launcher_epoch_t request = {101, 7, 9};

static void start(loom431_trial_t *t)
{
    *t = (loom431_trial_t){0};
    assert(loom431_expect(t, 101, job));
    assert(loom431_loaded(t, job, &vm, true));
    assert(loom431_renderable(t, job, owner, 30, 60));
}

static void display_done(loom431_trial_t *t)
{
    uint64_t epoch = loom431_frame_begin(t, renderer);
    assert(epoch && loom431_frame_done(t, epoch, 12, 11, 12, 12, true));
}

static void click_done(loom431_trial_t *t)
{
    uint32_t ticket = loom431_touch(t, owner, &touch, true, true);
    assert(ticket && loom431_callback_done(t, job, owner, ticket, true));
}

static void ready(loom431_trial_t *t)
{
    start(t);
    display_done(t);
    click_done(t);
}

static void queued(loom431_trial_t *t)
{
    ready(t);
    assert(loom431_confirm(t, request, job, owner, 40) == LOOM_HEALTH_OK);
    assert(loom431_observe(t) == LOOM431_QUEUED && !t->outcome_known);
}

static pthread_mutex_t serializer = PTHREAD_MUTEX_INITIALIZER;
typedef struct { loom431_trial_t *trial; bool claimed; loom431_work_t work; } worker_t;

static void *worker(void *argument)
{
    worker_t *w = argument;
    assert(pthread_mutex_lock(&serializer) == 0);
    w->claimed = loom431_claim(w->trial, job, owner, 41, &w->work);
    assert(pthread_mutex_unlock(&serializer) == 0);
    return NULL;
}

static void passed(const char *name)
{
    static unsigned n;
    printf("PASS %02u %s\n", ++n, name);
}

int main(void)
{
    loom431_trial_t t = {0};
    loom431_work_t work = {0};
    assert(!loom431_expect(&t, 0, job) && !loom431_expect(&t, 101, (loom431_job_t){&slot, 0}));
    assert(!loom431_expect(&t, 101, (loom431_job_t){NULL, 7}) && loom431_expect(&t, 101, job));
    assert(!loom431_expect(&t, 102, job));
    passed("boot and scheduler slot generation are reserved once");

    assert(!loom431_loaded(&t, reused, &vm, true));
    assert(!loom431_loaded(&t, (loom431_job_t){&other_slot, 7}, &vm, true));
    assert(!loom431_loaded(&t, job, &vm, false) && loom431_loaded(&t, job, &vm, true));
    passed("wrong slot, recycled slot and unrelated file cannot bind");

    loom418_owner_t wrong = owner; wrong.vm = &other_vm;
    assert(!loom431_renderable(&t, job, wrong, 30, 60));
    assert(!loom431_renderable(&t, reused, owner, 30, 60));
    assert(loom431_renderable(&t, job, owner, 30, 60));
    assert(!loom431_renderable(&t, job, owner, 30, 60));
    passed("only the loaded VM can arm the first frame");

    assert(!loom431_claim(&t, job, owner, 40, &work) &&
           loom431_confirm(&t, request, job, owner, 35) == LOOM_HEALTH_WAIT);
    display_done(&t);
    assert(loom431_confirm(&t, request, job, owner, 36) == LOOM_HEALTH_WAIT);
    passed("a complete display receipt without callback cannot queue");

    assert(!loom431_touch(&t, owner, &other_slot, true, true));
    uint32_t ticket = loom431_touch(&t, owner, &touch, true, true);
    assert(ticket && !loom431_callback_done(&t, reused, owner, ticket, true));
    assert(!loom431_callback_done(&t, job, owner, ticket, false) && !t.proof.touch_dispatched);
    assert(!loom431_callback_done(&t, job, owner, ticket, true));
    click_done(&t);
    passed("foreign or failed callback does not furnish touch proof");

    uint64_t first = t.frame.epoch;
    for (unsigned i = 0; i < 40; ++i) assert(loom431_observe(&t) == LOOM431_OPEN);
    assert(t.frame.phase == LOOM416_COMPLETE && t.frame.ticket == 12 && t.frame.epoch == first);
    assert(loom431_confirm(&t, request, job, owner, 40) == LOOM_HEALTH_OK);
    assert(t.frame.phase == LOOM416_TERMINAL && !t.frame.ticket);
    passed("diagnostics never consumes or replaces the one-shot frame");

    assert(loom431_confirm(&t, request, job, owner, 41) == LOOM_HEALTH_CLOSED);
    assert(loom431_claim(&t, job, owner, 41, &work));
    loom431_work_t duplicate;
    assert(!loom431_claim(&t, job, owner, 41, &duplicate));
    assert(loom431_finish(&t, work, true) && !loom431_finish(&t, work, true));
    assert(loom431_observe(&t) == LOOM431_SIMULATED && t.outcome_known && t.simulation_ok);
    passed("duplicate confirmation, worker and completion cannot repeat simulation");

    ready(&t);
    assert(loom431_confirm(&t, (loom_launcher_epoch_t){99, 7, 9}, job, owner, 40) == LOOM_HEALTH_MISMATCH);
    assert(loom431_confirm(&t, (loom_launcher_epoch_t){101, 8, 9}, job, owner, 40) == LOOM_HEALTH_MISMATCH);
    assert(loom431_confirm(&t, (loom_launcher_epoch_t){101, 7, 8}, job, owner, 40) == LOOM_HEALTH_MISMATCH);
    assert(t.frame.phase == LOOM416_COMPLETE);
    assert(loom431_confirm(&t, request, reused, owner, 40) == LOOM_HEALTH_CLOSED);
    passed("wire correlation never substitutes for the current native job");

    start(&t);
    click_done(&t);
    assert(loom431_confirm(&t, request, job, owner, 40) == LOOM_HEALTH_WAIT);
    const uint64_t frame = loom431_frame_begin(&t, renderer);
    assert(frame && !loom431_frame_done(&t, frame + 1, 12, 11, 12, 12, true));
    assert(!loom431_frame_done(&t, frame, 12, 11, 12, 11, true));
    assert(loom431_observe(&t) == LOOM431_REVOKED);
    passed("touch alone or inexact presenter completion cannot queue");

    ready(&t);
    loom431_job_revoked(&t, job);
    assert(loom431_confirm(&t, request, job, owner, 40) == LOOM_HEALTH_CLOSED);
    assert(!loom431_expect(&t, 101, job));
    passed("job exit before confirmation is terminal");

    queued(&t);
    loom431_job_revoked(&t, job);
    assert(!loom431_claim(&t, job, owner, 41, &work) && !work.epoch.boot);
    passed("job stop cancels a queued but unclaimed action");

    queued(&t);
    loom431_lease_revoked(&t, &session, 9);
    assert(!loom431_claim(&t, job, owner, 41, &work));
    passed("lease revocation cancels a queued action");

    queued(&t);
    loom431_lease_revoked(&t, &session, 8);
    loom431_lease_revoked(&t, &other_slot, 9);
    loom431_job_revoked(&t, reused);
    assert(loom431_claim(&t, job, owner, 41, &work));
    passed("late revocation of another identity cannot cancel this trial");

    queued(&t);
    wrong = owner; ++wrong.generation;
    assert(!loom431_claim(&t, job, wrong, 41, &work));
    queued(&t);
    wrong = owner; wrong.touch = &other_slot;
    assert(!loom431_claim(&t, job, wrong, 41, &work));
    queued(&t);
    assert(!loom431_claim(&t, reused, owner, 41, &work));
    passed("claim rechecks live lease, pointer input and non-recycled job");

    queued(&t);
    assert(!loom431_claim(&t, job, owner, 60, &work));
    assert(!loom431_claim(&t, job, owner, 59, &work));
    queued(&t);
    assert(!loom431_claim(&t, job, owner, 39, &work));
    passed("deadline and monotonic time checked again at claim");

    queued(&t);
    assert(loom431_claim(&t, job, owner, 41, &work));
    loom431_work_t stale = work; ++stale.epoch.boot;
    assert(!loom431_finish(&t, stale, true));
    assert(loom431_finish(&t, work, false) && loom431_observe(&t) == LOOM431_FAILED);
    assert(!loom431_claim(&t, job, owner, 42, &work));
    passed("stale completion rejected and uncertain failure never retried");

    queued(&t);
    assert(loom431_claim(&t, job, owner, 41, &work));
    loom431_lease_revoked(&t, &session, 9);
    assert(loom431_observe(&t) == LOOM431_REVOKED && !t.outcome_known);
    assert(loom431_finish(&t, work, true) && t.outcome_known && t.simulation_ok);
    assert(loom431_observe(&t) == LOOM431_REVOKED && !loom431_claim(&t, job, owner, 42, &work));
    passed("revoke after claim preserves simulated outcome but never publishes acceptance");

    queued(&t);
    worker_t a = {.trial = &t}, b = {.trial = &t};
    pthread_t first_worker, second_worker;
    assert(pthread_create(&first_worker, NULL, worker, &a) == 0);
    assert(pthread_create(&second_worker, NULL, worker, &b) == 0);
    assert(pthread_join(first_worker, NULL) == 0 && pthread_join(second_worker, NULL) == 0);
    assert(a.claimed != b.claimed);
    /* This simulates the out-of-domain execution, no OTA, NVS or I/O. */
    assert(pthread_mutex_trylock(&serializer) == 0);
    assert(pthread_mutex_unlock(&serializer) == 0);
    assert(pthread_mutex_lock(&serializer) == 0);
    assert(loom431_finish(&t, a.claimed ? a.work : b.work, true));
    assert(pthread_mutex_unlock(&serializer) == 0);
    passed("two workers sharing one serializer claim exactly once");

    t = (loom431_trial_t){0};
    loom431_abort(&t);
    assert(!loom431_expect(&t, 101, job));
    assert(loom431_confirm(&t, request, job, owner, 40) == LOOM_HEALTH_CLOSED);
    passed("abort before reservation is fail-closed for the boot");
    return 0;
}
