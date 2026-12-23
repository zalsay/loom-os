#ifndef LOOM462_STARTUP_CHECK_H
#define LOOM462_STARTUP_CHECK_H

#include "../managed_launcher_431/native_trial.h"

typedef enum {
    LOOM462_PENDING, LOOM462_OBSERVED, LOOM462_FAILED,
} loom462_startup_t;

static inline void loom462_reject(loom462_startup_t *check)
{
    if (*check == LOOM462_PENDING) *check = LOOM462_FAILED;
}

/* Called by the fixed Launcher worker with the current owner locked all the
 * way through LVGL, handoff, presenter and the native owner serializer.
 * One positive observation per trial. Not a live-health or write permit. */
static inline bool loom462_sample(loom462_startup_t *check, const loom431_trial_t *trial,
                                 loom418_owner_t owner, uint64_t now_ms)
{
    const loom429_join_t *join = &trial->join;
    if (*check != LOOM462_PENDING || trial->stage != LOOM431_OPEN ||
            !trial->boot || !trial->job.slot || !trial->job.generation ||
            join->invalidated || join->bound.epoch.boot != trial->boot ||
            join->bound.epoch.job != trial->job.generation ||
            !owner.touch || join->bound.epoch.lease != owner.generation ||
            !loom418_running(&trial->proof, owner))
        return false;

    if (now_ms < join->gate.last_ms || now_ms >= join->gate.deadline_ms) {
        loom462_reject(check);
        return false;
    }
    const loom416_ledger_t *frame = &trial->frame;
    if (frame->phase != LOOM416_COMPLETE || !frame->ticket || !frame->epoch ||
            frame->epoch != join->frame_epoch || frame->owner.session != owner.session ||
            frame->owner.display != owner.display || frame->owner.root != owner.root ||
            frame->owner.generation != owner.generation)
        return false;

    *check = LOOM462_OBSERVED;
    return true;
}

bool loom462_service_poll(const void *vm, const void *session, const void *display,
                          const void *root);
bool loom462_owner_poll(loom418_owner_t owner, const void *task, uint64_t now_ms);
void loom462_poll_error(const void *vm);

#endif
