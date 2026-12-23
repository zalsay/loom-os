#include "confirmation.h"
#include <string.h>

static bool nonzero(const uint8_t *bytes, size_t size)
{
    for (size_t i = 0; i < size; ++i)
        if (bytes[i]) return true;
    return false;
}

static bool valid_boot(const loom470_boot_t *boot)
{
    return boot && boot->iris_boot && nonzero(boot->device_id, sizeof(boot->device_id)) &&
           nonzero(boot->image.image_sha256, sizeof(boot->image.image_sha256)) &&
           nonzero(boot->image.elf_sha256, sizeof(boot->image.elf_sha256));
}

static bool same_boot(const loom470_boot_t *a, const loom470_boot_t *b)
{
    return valid_boot(a) && valid_boot(b) && a->iris_boot == b->iris_boot &&
           !memcmp(a->device_id, b->device_id, sizeof(a->device_id)) &&
           !memcmp(a->image.image_sha256, b->image.image_sha256, sizeof(a->image.image_sha256)) &&
           !memcmp(a->image.elf_sha256, b->image.elf_sha256, sizeof(a->image.elf_sha256));
}

static bool observed_ota(loom451_capture_t r)
{
    loom450_snapshot_t s = r.snapshot;
    return r.status == LOOM451_RECOVERY_UNVERIFIED && s.expected_image &&
           s.running_addr == LOOM450_MAIN_APP_ADDR && s.boot_addr == s.running_addr &&
           s.active_sequence && s.active_sequence != UINT32_MAX &&
           (s.ota == LOOM450_OTA_PENDING || s.ota == LOOM450_OTA_VALID);
}

bool loom470_sample(const loom470_boot_t *boot, uint64_t started_ms,
                    uint8_t scratch[LOOM452_PAGE_SIZE], loom470_readback_t *out)
{
    if (!out) return false;
    *out = (loom470_readback_t){0};
    if (!scratch || !started_ms || !valid_boot(boot)) return false;
    const loom451_capture_t a = loom451_read_recovery(&boot->image);
    if (!observed_ota(a)) return false;
    const loom452_keys_t keys = loom452_read_sysmeta(scratch);
    if (keys.status != LOOM452_OK) return false;
    const loom451_capture_t b = loom451_read_recovery(&boot->image);
    if (!observed_ota(b) || a.snapshot.active_sequence != b.snapshot.active_sequence ||
            a.snapshot.ota != b.snapshot.ota) return false;
    *out = (loom470_readback_t){.boot = *boot, .captured_ms = started_ms, .snapshot = b.snapshot};
    out->snapshot.last_good = keys.last_good;
    out->snapshot.target = keys.target;
    if (loom450_observe(out->snapshot) != LOOM450_OBSERVATION_UNKNOWN) return true;
    *out = (loom470_readback_t){0};
    return false;
}

bool loom470_begin(loom470_confirmation_t *f, loom431_trial_t *trial,
                   const loom470_approval_t *approval, const loom470_boot_t *current,
                   const loom470_readback_t *before, loom_launcher_epoch_t request,
                   loom431_job_t job, loom418_owner_t owner, uint64_t now)
{
    if (!f || f->phase != LOOM470_UNUSED || !trial || !approval || !before ||
            !same_boot(&approval->expected, current) || !same_boot(current, &before->boot) ||
            !approval->writer_boot || approval->writer_boot == current->iris_boot ||
            !before->captured_ms || before->captured_ms < trial->join.gate.last_ms ||
            before->captured_ms > now || now >= trial->join.gate.deadline_ms ||
            loom450_plan(before->snapshot, LOOM450_CONFIRM_ONCE) != LOOM450_CONFIRM_ONCE) return false;
    if (loom431_confirm(trial, request, job, owner, now) != LOOM_HEALTH_OK) return false;
    loom431_work_t work;
    if (!loom431_claim(trial, job, owner, now, &work)) return false;
    *f = (loom470_confirmation_t){LOOM470_CLAIMED, trial, work, *before, now};
    return true;
}

loom470_result_t loom470_finish(loom470_confirmation_t *f, const loom470_boot_t *current,
                                const loom470_readback_t *after, bool api_ok,
                                loom431_job_t job, loom418_owner_t owner, uint64_t now)
{
    loom470_result_t r = {.readback = LOOM450_WRITE_UNVERIFIED};
    if (!f || f->phase != LOOM470_CLAIMED) return r;
    f->phase = LOOM470_FINISHED;
    r.completed = true;
    loom431_trial_t *trial = f->trial;
    const bool stable_boot = same_boot(&f->before.boot, current);
    if (stable_boot && after && same_boot(current, &after->boot) &&
            after->captured_ms >= f->claimed_ms && after->captured_ms <= now)
        r.readback = loom450_result(LOOM450_CONFIRM_ONCE, api_ok, f->before.snapshot, after->snapshot);
    const bool live = stable_boot && loom431_observe(trial) == LOOM431_IN_FLIGHT &&
                      job.slot == trial->job.slot && job.generation == trial->job.generation &&
                      now >= f->claimed_ms && now < trial->join.gate.deadline_ms &&
                      loom418_running(&trial->proof, owner);
    const bool eligible = live && r.readback == LOOM450_WRITE_VERIFIED;
    r.would_allow_health = loom431_finish(trial, f->work, eligible) && eligible &&
                           loom431_observe(trial) == LOOM431_SIMULATED;
    return r;
}
