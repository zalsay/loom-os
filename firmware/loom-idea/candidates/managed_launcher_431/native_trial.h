#ifndef LOOM431_NATIVE_TRIAL_H
#define LOOM431_NATIVE_TRIAL_H

#include "../managed_launcher_429/health_join.h"

typedef struct {
    const void *slot;
    uint32_t generation;
} loom431_job_t;

typedef enum {
    LOOM431_OPEN, LOOM431_QUEUED, LOOM431_IN_FLIGHT,
    LOOM431_SIMULATED, LOOM431_FAILED, LOOM431_REVOKED,
} loom431_stage_t;

typedef struct {
    loom_launcher_epoch_t epoch;
} loom431_work_t;

/* Static zero-init, one trial per boot; address must remain stable. Every
 * call, including status reads, runs in the SAME serialized native owner
 * domain. Never execute simulation or storage I/O in that domain. Native
 * lifecycle events and current-owner snapshots are not RPC arguments. */
typedef struct {
    loom429_join_t join;
    loom416_ledger_t frame;
    loom418_proof_t proof;
    loom431_job_t job;
    uint64_t boot;
    loom431_stage_t stage;
    bool revoked_in_flight;
    bool outcome_known;
    bool simulation_ok;
} loom431_trial_t;

bool loom431_expect(loom431_trial_t *, uint64_t native_boot, loom431_job_t reserved_job);
bool loom431_loaded(loom431_trial_t *, loom431_job_t actual_job, const void *vm, bool fixed_rom_file);
bool loom431_renderable(loom431_trial_t *, loom431_job_t, loom418_owner_t, uint64_t now, uint64_t deadline);
uint64_t loom431_frame_begin(loom431_trial_t *, loom416_owner_t);
bool loom431_frame_done(loom431_trial_t *, uint64_t epoch, uint64_t ticket, uint64_t previous,
                        uint64_t submitted, uint64_t completed, bool presenter_healthy);
uint32_t loom431_touch(loom431_trial_t *, loom418_owner_t, const void *source,
                       bool real_click, bool owned_target);
bool loom431_callback_done(loom431_trial_t *, loom431_job_t, loom418_owner_t,
                           uint32_t ticket, bool success);
void loom431_job_revoked(loom431_trial_t *, loom431_job_t);
void loom431_lease_revoked(loom431_trial_t *, const void *session, uint32_t generation);
void loom431_abort(loom431_trial_t *);

/* Successful confirmation queues work. It does NOT represent a commit. */
loom_health_result_t loom431_confirm(loom431_trial_t *, loom_launcher_epoch_t request,
                                    loom431_job_t current_job, loom418_owner_t current_owner, uint64_t now);
/* The worker atomically claims at most one simulated action and then
 * releases the owner serializer before doing it. Never use for real I/O. */
bool loom431_claim(loom431_trial_t *, loom431_job_t current_job, loom418_owner_t current_owner,
                   uint64_t now, loom431_work_t *);
bool loom431_finish(loom431_trial_t *, loom431_work_t, bool simulated_ok);
/* Diagnostics only: returns a value, never arms/takes/cancels a receipt. */
loom431_stage_t loom431_observe(const loom431_trial_t *);
#endif
