#include "native_trial.h"

static bool same_job(loom431_job_t a, loom431_job_t b)
{
    return a.slot && a.generation && a.slot == b.slot && a.generation == b.generation;
}

static bool same_epoch(loom_launcher_epoch_t a, loom_launcher_epoch_t b)
{
    return a.boot == b.boot && a.job == b.job && a.lease == b.lease;
}

static loom416_owner_t frame_owner(loom418_owner_t owner)
{
    return (loom416_owner_t){owner.session, owner.display, owner.root, owner.generation};
}

static loom429_live_t live(const loom431_trial_t *t, loom431_job_t job, loom418_owner_t owner)
{
    return (loom429_live_t){{t->boot, same_job(t->job, job) ? job.generation : 0,
                            owner.generation}, owner};
}

bool loom431_expect(loom431_trial_t *t, uint64_t boot, loom431_job_t job)
{
    if (!boot || !job.slot || !job.generation || t->boot || t->stage != LOOM431_OPEN ||
            !loom418_expect(&t->proof)) return false;
    t->boot = boot;
    t->job = job;
    return true;
}

bool loom431_loaded(loom431_trial_t *t, loom431_job_t job, const void *vm, bool fixed_rom_file)
{
    return t->stage == LOOM431_OPEN && same_job(t->job, job) &&
           loom418_load(&t->proof, vm, fixed_rom_file, true);
}

bool loom431_renderable(loom431_trial_t *t, loom431_job_t job, loom418_owner_t owner,
                        uint64_t now, uint64_t deadline)
{
    if (t->stage != LOOM431_OPEN || !same_job(t->job, job) || t->frame.epoch ||
            !owner.touch || deadline <= now || !loom418_bind(&t->proof, owner)) return false;
    if (!loom416_arm(&t->frame, frame_owner(owner)) ||
            loom429_begin(&t->join, live(t, job, owner), &t->frame, &t->proof,
                          now, deadline) != LOOM_HEALTH_OK) {
        loom431_abort(t);
        return false;
    }
    return true;
}

uint64_t loom431_frame_begin(loom431_trial_t *t, loom416_owner_t owner)
{
    return t->stage == LOOM431_OPEN ? loom416_begin(&t->frame, owner) : 0;
}

bool loom431_frame_done(loom431_trial_t *t, uint64_t epoch, uint64_t ticket, uint64_t previous,
                        uint64_t submitted, uint64_t completed, bool healthy)
{
    if (t->stage != LOOM431_OPEN || !epoch || t->frame.epoch != epoch ||
            t->frame.phase != LOOM416_RENDERING) return false;
    if (!loom416_exact_transfer(ticket, previous, submitted, completed, healthy) ||
            !loom416_finish(&t->frame, epoch, ticket)) {
        loom431_abort(t);
        return false;
    }
    return true;
}

uint32_t loom431_touch(loom431_trial_t *t, loom418_owner_t owner, const void *source,
                       bool click, bool owned_target)
{
    return t->stage == LOOM431_OPEN ?
           loom418_enqueue(&t->proof, owner, source, click, owned_target) : 0;
}

bool loom431_callback_done(loom431_trial_t *t, loom431_job_t job, loom418_owner_t owner,
                           uint32_t ticket, bool success)
{
    return t->stage == LOOM431_OPEN && same_job(t->job, job) &&
           loom418_dispatch(&t->proof, ticket, owner, success);
}

void loom431_abort(loom431_trial_t *t)
{
    if (t->stage == LOOM431_IN_FLIGHT) t->revoked_in_flight = true;
    else t->stage = LOOM431_REVOKED;
    loom429_invalidate(&t->join);
    loom416_cancel(&t->frame, t->frame.epoch);
    loom418_end(&t->proof, 0, 0, true);
}

void loom431_job_revoked(loom431_trial_t *t, loom431_job_t job)
{
    if (same_job(t->job, job)) loom431_abort(t);
}

void loom431_lease_revoked(loom431_trial_t *t, const void *session, uint32_t generation)
{
    loom418_owner_t owner = t->join.bound.owner;
    if (session && generation && session == owner.session && generation == owner.generation)
        loom431_abort(t);
}

static bool queue_simulation(void *ctx)
{
    /* This callback only changes the serialized in-memory phase. */
    loom431_trial_t *t = ctx;
    t->stage = LOOM431_QUEUED;
    return true;
}

loom_health_result_t loom431_confirm(loom431_trial_t *t, loom_launcher_epoch_t request,
                                    loom431_job_t job, loom418_owner_t owner, uint64_t now)
{
    if (t->stage != LOOM431_OPEN) return LOOM_HEALTH_CLOSED;
    const loom_health_result_t r = loom429_confirm(&t->join, request, live(t, job, owner), now,
                                                   queue_simulation, t);
    if (r == LOOM_HEALTH_CLOSED) loom431_abort(t);
    return r;
}

bool loom431_claim(loom431_trial_t *t, loom431_job_t job, loom418_owner_t owner,
                   uint64_t now, loom431_work_t *work)
{
    if (!work) return false;
    *work = (loom431_work_t){0};
    if (t->stage != LOOM431_QUEUED) return false;
    const loom429_live_t current = live(t, job, owner);
    if (!same_epoch(current.epoch, t->join.bound.epoch) ||
            !loom418_running(&t->proof, owner) || now < t->join.gate.last_ms ||
            now >= t->join.gate.deadline_ms) {
        loom431_abort(t);
        return false;
    }
    work->epoch = current.epoch;
    t->stage = LOOM431_IN_FLIGHT;
    return true;
}

bool loom431_finish(loom431_trial_t *t, loom431_work_t work, bool ok)
{
    if (t->stage != LOOM431_IN_FLIGHT || !same_epoch(work.epoch, t->join.bound.epoch)) return false;
    t->outcome_known = true;
    t->simulation_ok = ok;
    t->stage = t->revoked_in_flight ? LOOM431_REVOKED : ok ? LOOM431_SIMULATED : LOOM431_FAILED;
    return true;
}

loom431_stage_t loom431_observe(const loom431_trial_t *t)
{
    return t->revoked_in_flight ? LOOM431_REVOKED : t->stage;
}
