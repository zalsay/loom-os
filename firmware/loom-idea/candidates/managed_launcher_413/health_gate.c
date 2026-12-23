#include "health_gate.h"

#define ALL_PROOFS (LOOM_PROOF_LAUNCHER_TRANSFER | LOOM_PROOF_LUA_RUNNING | LOOM_PROOF_TOUCH_DISPATCH)

static bool same_epoch(loom_launcher_epoch_t a, loom_launcher_epoch_t b)
{
    return a.boot == b.boot && a.job == b.job && a.lease == b.lease;
}

loom_health_result_t loom_health_begin(loom_health_gate_t *gate,
                                      loom_launcher_epoch_t epoch,
                                      uint64_t now_ms, uint64_t deadline_ms)
{
    if (!gate || !epoch.boot || !epoch.job || !epoch.lease || deadline_ms <= now_ms)
        return LOOM_HEALTH_INVALID;
    if (gate->state != LOOM_GATE_UNUSED)
        return LOOM_HEALTH_CLOSED;
    *gate = (loom_health_gate_t){ .epoch = epoch, .last_ms = now_ms,
        .deadline_ms = deadline_ms, .state = LOOM_GATE_PENDING };
    return LOOM_HEALTH_OK;
}

static loom_health_result_t check_epoch(const loom_health_gate_t *gate,
                                       loom_launcher_epoch_t epoch)
{
    if (!gate)
        return LOOM_HEALTH_INVALID;
    if (gate->state == LOOM_GATE_UNUSED)
        return LOOM_HEALTH_WAIT;
    return same_epoch(gate->epoch, epoch) ? LOOM_HEALTH_OK : LOOM_HEALTH_MISMATCH;
}

static loom_health_result_t check_time(loom_health_gate_t *gate, uint64_t now_ms)
{
    if (now_ms < gate->last_ms || now_ms >= gate->deadline_ms) {
        gate->state = LOOM_GATE_CLOSED;
        return LOOM_HEALTH_CLOSED;
    }
    gate->last_ms = now_ms;
    return LOOM_HEALTH_OK;
}

loom_health_result_t loom_health_record(loom_health_gate_t *gate,
                                       loom_launcher_epoch_t epoch, uint64_t now_ms,
                                       loom_launcher_proof_t proof, bool success)
{
    if (proof != LOOM_PROOF_LAUNCHER_TRANSFER && proof != LOOM_PROOF_LUA_RUNNING &&
        proof != LOOM_PROOF_TOUCH_DISPATCH)
        return LOOM_HEALTH_INVALID;
    loom_health_result_t checked = check_epoch(gate, epoch);
    if (checked != LOOM_HEALTH_OK)
        return checked;
    if (gate->state != LOOM_GATE_PENDING || check_time(gate, now_ms) != LOOM_HEALTH_OK)
        return LOOM_HEALTH_CLOSED;
    if (!success) {
        gate->state = LOOM_GATE_CLOSED;
        return LOOM_HEALTH_CLOSED;
    }
    gate->proofs |= (unsigned)proof;
    return LOOM_HEALTH_OK;
}

loom_health_result_t loom_health_invalidate(loom_health_gate_t *gate,
                                           loom_launcher_epoch_t epoch)
{
    loom_health_result_t checked = check_epoch(gate, epoch);
    if (checked != LOOM_HEALTH_OK)
        return checked;
    if (gate->state != LOOM_GATE_PENDING)
        return LOOM_HEALTH_CLOSED;
    gate->state = LOOM_GATE_CLOSED;
    return LOOM_HEALTH_OK;
}

loom_health_result_t loom_health_accept(loom_health_gate_t *gate,
                                       loom_launcher_epoch_t epoch, uint64_t now_ms,
                                       loom_health_commit_fn commit, void *ctx)
{
    loom_health_result_t checked = check_epoch(gate, epoch);
    if (checked != LOOM_HEALTH_OK)
        return checked;
    if (gate->state == LOOM_GATE_ACCEPTED)
        return LOOM_HEALTH_OK; /* Same-epoch acknowledgement, no second write. */
    if (gate->state == LOOM_GATE_COMMIT_FAILED)
        return LOOM_HEALTH_COMMIT_FAILED;
    if (gate->state != LOOM_GATE_PENDING || check_time(gate, now_ms) != LOOM_HEALTH_OK)
        return LOOM_HEALTH_CLOSED;
    if (gate->proofs != ALL_PROOFS)
        return LOOM_HEALTH_WAIT;
    if (!commit)
        return LOOM_HEALTH_INVALID;
    gate->state = LOOM_GATE_COMMITTING;
    if (!commit(ctx)) {
        gate->state = LOOM_GATE_COMMIT_FAILED;
        return LOOM_HEALTH_COMMIT_FAILED;
    }
    gate->state = LOOM_GATE_ACCEPTED;
    return LOOM_HEALTH_OK;
}
