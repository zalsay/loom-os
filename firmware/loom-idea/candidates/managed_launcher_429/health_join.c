#include "health_join.h"

static bool equal_epoch(loom_launcher_epoch_t a, loom_launcher_epoch_t b)
{
    return a.boot == b.boot && a.job == b.job && a.lease == b.lease;
}

static bool valid_epoch(loom_launcher_epoch_t e)
{
    return e.boot && e.job && e.lease;
}

static loom416_owner_t frame_owner(loom418_owner_t o)
{
    return (loom416_owner_t){o.session, o.display, o.root, o.generation};
}

static bool owns_frame(loom416_owner_t a, loom416_owner_t b)
{
    return a.session == b.session && a.display == b.display &&
           a.root == b.root && a.generation == b.generation;
}

static bool same_owner(loom418_owner_t a, loom418_owner_t b)
{
    return a.vm == b.vm && a.touch == b.touch && owns_frame(frame_owner(a), frame_owner(b));
}

loom_health_result_t loom429_begin(loom429_join_t *j, loom429_live_t live,
                                    loom416_ledger_t *display, const loom418_proof_t *lua,
                                    uint64_t now_ms, uint64_t deadline_ms)
{
    if (!j) return LOOM_HEALTH_INVALID;
    if (j->invalidated || j->gate.state != LOOM_GATE_UNUSED) return LOOM_HEALTH_CLOSED;
    if (!valid_epoch(live.epoch) || live.epoch.lease != live.owner.generation ||
            !display || !lua || !live.owner.touch || deadline_ms <= now_ms)
        return LOOM_HEALTH_INVALID;
    if (!loom418_running(lua, live.owner) || lua->pending || lua->touch_dispatched ||
            display->phase != LOOM416_ARMED ||
            !display->epoch || !owns_frame(display->owner, frame_owner(live.owner)))
        return LOOM_HEALTH_WAIT;
    const loom_health_result_t r = loom_health_begin(&j->gate, live.epoch, now_ms, deadline_ms);
    if (r == LOOM_HEALTH_OK) {
        j->bound = live;
        j->display = display;
        j->lua = lua;
        j->frame_epoch = display->epoch;
    }
    return r;
}

void loom429_invalidate(loom429_join_t *j)
{
    if (!j) return;
    j->invalidated = true;
    (void)loom_health_invalidate(&j->gate, j->bound.epoch);
}

static loom_health_result_t close_trial(loom429_join_t *j)
{
    loom429_invalidate(j);
    return LOOM_HEALTH_CLOSED;
}

loom_health_result_t loom429_confirm(loom429_join_t *j, loom_launcher_epoch_t request,
                                      loom429_live_t live, uint64_t now_ms,
                                      loom_health_commit_fn commit, void *ctx)
{
    if (!j || !valid_epoch(request)) return LOOM_HEALTH_INVALID;
    if (j->invalidated || j->gate.state == LOOM_GATE_COMMITTING) return LOOM_HEALTH_CLOSED;
    if (j->gate.state == LOOM_GATE_UNUSED) return LOOM_HEALTH_WAIT;
    if (!equal_epoch(j->bound.epoch, request)) return LOOM_HEALTH_MISMATCH;

    /* Recheck the real owner, not just the correlation fields on the wire.
     * Includes VM, pointer input device, and the live Lua state. */
    if (!equal_epoch(j->bound.epoch, live.epoch) ||
            !same_owner(j->bound.owner, live.owner) || !loom418_running(j->lua, live.owner))
        return close_trial(j);
    if (j->gate.state == LOOM_GATE_COMMIT_FAILED) return LOOM_HEALTH_COMMIT_FAILED;
    if (j->gate.state == LOOM_GATE_ACCEPTED) return LOOM_HEALTH_OK;
    if (j->gate.state != LOOM_GATE_PENDING) return LOOM_HEALTH_CLOSED;

    const loom416_owner_t owner = frame_owner(live.owner);
    const loom416_ledger_t *frame = j->display;
    if (frame->epoch != j->frame_epoch || !owns_frame(frame->owner, owner) ||
            (frame->phase != LOOM416_ARMED && frame->phase != LOOM416_RENDERING &&
             frame->phase != LOOM416_COMPLETE)) return close_trial(j);

    /* Incomplete confirmations still advance the monotonic window. The
     * initial Lua state is never sufficient without a fresh check here. */
    loom_health_result_t r = loom_health_record(&j->gate, request, now_ms,
                                                 LOOM_PROOF_LUA_RUNNING, true);
    if (r != LOOM_HEALTH_OK) return r;
    if (!j->lua->touch_dispatched || frame->phase != LOOM416_COMPLETE) return LOOM_HEALTH_WAIT;
    if (!commit) return LOOM_HEALTH_INVALID;
    if (!loom416_take(j->display, owner, j->frame_epoch)) return close_trial(j);
    r = loom_health_record(&j->gate, request, now_ms, LOOM_PROOF_LAUNCHER_TRANSFER, true);
    if (r != LOOM_HEALTH_OK) return close_trial(j);
    r = loom_health_record(&j->gate, request, now_ms, LOOM_PROOF_TOUCH_DISPATCH, true);
    if (r != LOOM_HEALTH_OK) return close_trial(j);
    return loom_health_accept(&j->gate, request, now_ms, commit, ctx);
}

