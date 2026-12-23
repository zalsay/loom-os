/* Included by the S31 owner wiring after the native timer declaration. */
#include "observer.h"
#include "esp_iris.h"
#include <string.h>

static bool loom471_sample_attempted;

/* Called only under owner_lock. A rejected proof ticket does not suppress
 * ordinary Lua input dispatch. This is the frame-first rule from 449. */
static uint32_t loom471_touch_ticket(loom418_owner_t owner, const void *source)
{
    return trial.frame.phase == LOOM416_COMPLETE ?
           loom431_touch(&trial, owner, source, true, true) : 0;
}

typedef struct {
    loom_launcher_epoch_t run;
    uint64_t frame_epoch, frame_ticket;
} loom471_witness_t;

static bool loom471_witness(uint64_t now, loom471_witness_t *out)
{
    const loom429_join_t *j = &trial.join;
    const loom418_owner_t o = j->bound.owner;
    const loom416_owner_t f = trial.frame.owner;
    if (loom431_observe(&trial) != LOOM431_OPEN || j->invalidated ||
            j->gate.state != LOOM_GATE_PENDING || !now || now < j->gate.last_ms ||
            now >= j->gate.deadline_ms || !trial.boot || trial.boot != j->bound.epoch.boot ||
            !trial.job.slot || !trial.job.generation || trial.job.generation != j->bound.epoch.job ||
            !o.generation || o.generation != j->bound.epoch.lease ||
            !loom418_running(&trial.proof, o) || !trial.proof.touch_dispatched ||
            o.session != f.session || o.display != f.display || o.root != f.root ||
            o.generation != f.generation || trial.frame.phase != LOOM416_COMPLETE ||
            !trial.frame.epoch || trial.frame.epoch != j->frame_epoch || !trial.frame.ticket)
        return false;
    *out = (loom471_witness_t){j->bound.epoch, trial.frame.epoch, trial.frame.ticket};
    return true;
}

static bool loom471_iris_matches(const loom470_boot_t *expected)
{
    esp_iris_status_t s;
    return esp_iris_get_status(&s) == ESP_OK && s.started &&
           s.lifecycle == ESP_IRIS_LIFECYCLE_RUNNING && s.boot_id == expected->iris_boot &&
           !memcmp(s.device_id, expected->device_id, sizeof(s.device_id));
}

static uint64_t loom471_now(void)
{
    const int64_t us = esp_timer_get_time();
    return us > 0 ? (uint64_t)us / 1000u : 0;
}

bool loom471_observe(const loom470_boot_t *expected, uint8_t scratch[LOOM452_PAGE_SIZE],
                     loom470_readback_t *out)
{
    if (!out) return false;
    *out = (loom470_readback_t){0};
    if (!expected || !scratch || !expected->iris_boot) return false;
    const loom470_boot_t identity = *expected;
    if (!loom471_iris_matches(&identity)) return false;

    loom471_witness_t before, after;
    const uint64_t started = loom471_now();
    portENTER_CRITICAL(&owner_lock);
    const bool claim = !loom471_sample_attempted && loom471_witness(started, &before);
    if (claim) loom471_sample_attempted = true;
    portEXIT_CRITICAL(&owner_lock);
    if (!claim) return false;

    loom470_readback_t sample;
    if (!loom470_sample(&identity, started, scratch, &sample) || !loom471_iris_matches(&identity))
        return false;

    const uint64_t ended = loom471_now();
    portENTER_CRITICAL(&owner_lock);
    const bool same = ended >= started && loom471_witness(ended, &after) &&
                      after.run.boot == before.run.boot && after.run.job == before.run.job &&
                      after.run.lease == before.run.lease && after.frame_epoch == before.frame_epoch &&
                      after.frame_ticket == before.frame_ticket;
    portEXIT_CRITICAL(&owner_lock);
    if (same) *out = sample;
    return same;
}
