#ifndef LOOM470_CONFIRMATION_H
#define LOOM470_CONFIRMATION_H

#include "../managed_launcher_431/native_trial.h"
#include "../managed_launcher_451/recovery_snapshot.h"
#include "../managed_launcher_452/sysmeta_reader.h"

typedef struct {
    uint8_t device_id[16];
    uint64_t iris_boot;
    loom451_expected_image_t image;
} loom470_boot_t;

/* Must originate from an independent trusted install/approval handoff.
 * This rehearsal does not authenticate or produce such a handoff. A valid
 * Launcher snapshot, values copied from live STATUS, and wire fields alone
 * cannot serve as one. Iris and Launcher boot counters are separate domains. */
typedef struct {
    uint64_t writer_boot;
    loom470_boot_t expected;
} loom470_approval_t;

typedef struct {
    loom470_boot_t boot;
    uint64_t captured_ms;
    loom450_snapshot_t snapshot;
} loom470_readback_t;

/* Task context only, outside UI/owner locks. Native reader input must bind
 * this exact board/boot and the approved digests. Caller timestamps sampling
 * start (not an arbitrarily updated cache timestamp). Bracket raw metadata
 * with two OTA reads; this does not exclude writers or make a transaction. */
bool loom470_sample(const loom470_boot_t *, uint64_t started_ms,
                    uint8_t scratch[LOOM452_PAGE_SIZE], loom470_readback_t *);

typedef enum { LOOM470_UNUSED, LOOM470_CLAIMED, LOOM470_FINISHED } loom470_phase_t;
typedef struct {
    loom470_phase_t phase;
    loom431_trial_t *trial;
    loom431_work_t work;
    loom470_readback_t before;
    uint64_t claimed_ms;
} loom470_confirmation_t;

typedef struct {
    bool completed;
    loom450_result_t readback;
    bool would_allow_health;
} loom470_result_t;

/* Rehearsal only, zero-init and use once per trial. Call begin and finish
 * under the same native owner serializer used by 431. The source and proof
 * are independent; request_epoch only correlates an already approved request.
 * Never attach a real commit to this claim: there is no writer arbitration. */
bool loom470_begin(loom470_confirmation_t *, loom431_trial_t *,
                   const loom470_approval_t *, const loom470_boot_t *current,
                   const loom470_readback_t *, loom_launcher_epoch_t request_epoch,
                   loom431_job_t, loom418_owner_t, uint64_t now_ms);

/* Classify simulated API result plus fresh readback even after revocation.
 * A verified storage outcome is distinct from a still-live health decision.
 * No HEALTHY publication, repair, or write callback is provided. */
loom470_result_t loom470_finish(loom470_confirmation_t *, const loom470_boot_t *current,
                                const loom470_readback_t *, bool simulated_api_ok,
                                loom431_job_t, loom418_owner_t, uint64_t now_ms);

#endif
