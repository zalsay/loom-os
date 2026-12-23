#include "handoff.h"

static bool valid_key(lh_key key)
{
    return key.owner != 0 && key.generation != 0 && key.request != 0;
}

static lh_result match(const lh_handoff *h, lh_key key)
{
    if (!h || h->phase < LH_RUNNING || h->phase > LH_QUARANTINED || !valid_key(key))
        return LH_INVALID;
    if (h->key.owner != key.owner || h->key.generation != key.generation || h->key.request != key.request)
        return LH_STALE;
    return LH_OK;
}

static lh_result mutation(lh_handoff *h, lh_key key)
{
    const lh_result result = match(h, key);
    if (result != LH_OK) return result;
    if (h->phase == LH_CLEANING) return LH_BUSY;
    if (h->phase == LH_QUARANTINED) return LH_BLOCKED;
    return LH_OK;
}

static lh_result quarantine(lh_handoff *h, lh_failure stage, int error)
{
    h->handoff_error = error;
    h->failure_stage = stage;
    h->phase = LH_QUARANTINED;
    return LH_BLOCKED;
}

lh_result lh_init(lh_handoff *h, lh_key key)
{
    if (!h || !valid_key(key)) return LH_INVALID;
    if (h->phase != LH_NEW) return LH_ALREADY;
    *h = (lh_handoff){.key = key, .phase = LH_RUNNING};
    return LH_OK;
}

lh_result lh_note_stopped(lh_handoff *h, lh_key key, int execution_result)
{
    const lh_result result = mutation(h, key);
    if (result != LH_OK) return result;
    if (h->phase != LH_RUNNING) return LH_ALREADY;
    h->execution_result = execution_result;
    h->phase = LH_WAIT_DRAIN;
    return LH_OK;
}

lh_result lh_note_drain(lh_handoff *h, lh_key key, unsigned evidence, int drain_error)
{
    const lh_result result = mutation(h, key);
    if (result != LH_OK) return result;
    if ((evidence & ~(unsigned)LH_FULL_DRAIN) != 0) return LH_INVALID;
    if (h->phase == LH_RUNNING) return LH_PENDING;
    if (h->phase != LH_WAIT_DRAIN) return LH_ALREADY;
    if (drain_error != 0) return quarantine(h, LH_FAILED_DRAIN, drain_error);
    if (evidence != LH_FULL_DRAIN) return LH_PENDING;
    h->phase = LH_DRAINED;
    return LH_OK;
}

lh_result lh_run_cleanup(lh_handoff *h, lh_key key, lh_cleanup_fn cleanup, void *arg)
{
    const lh_result result = mutation(h, key);
    if (result != LH_OK) return result;
    if (!cleanup) return LH_INVALID;
    if (h->phase == LH_RELEASED) return LH_ALREADY;
    if (h->phase != LH_DRAINED) return LH_PENDING;

    /* Publish the guard before invoking external code. No nested release/claim. */
    h->phase = LH_CLEANING;
    const int error = cleanup(arg);
    if (error != 0) return quarantine(h, LH_FAILED_CLEANUP, error);
    h->phase = LH_RELEASED;
    return LH_OK;
}

lh_result lh_take_vm_close(lh_handoff *h, lh_key key)
{
    const lh_result result = mutation(h, key);
    if (result != LH_OK) return result;
    if (h->phase != LH_RELEASED) return LH_PENDING;
    if (h->vm_close_claimed) return LH_ALREADY;
    h->vm_close_claimed = true;
    return LH_OK;
}

lh_result lh_read(const lh_handoff *h, lh_key key, lh_view *out)
{
    if (!out) return LH_INVALID;
    const lh_result result = match(h, key);
    if (result != LH_OK) return result;
    *out = (lh_view){
        .phase = h->phase,
        .execution_stopped = h->phase != LH_RUNNING,
        .resources_released = h->phase == LH_RELEASED,
        .vm_close_claimed = h->vm_close_claimed,
        .execution_result = h->execution_result,
        .failure_stage = h->failure_stage,
        .handoff_error = h->handoff_error,
    };
    return LH_OK;
}
