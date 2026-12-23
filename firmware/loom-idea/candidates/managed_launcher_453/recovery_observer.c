#include "recovery_observer.h"

static bool observed(loom451_capture_t r)
{
    const loom450_snapshot_t s = r.snapshot;
    return r.status == LOOM451_RECOVERY_UNVERIFIED && s.expected_image &&
           s.running_addr == LOOM450_MAIN_APP_ADDR && s.boot_addr == s.running_addr &&
           s.active_sequence != 0 && s.active_sequence != UINT32_MAX &&
           (s.ota == LOOM450_OTA_PENDING || s.ota == LOOM450_OTA_VALID);
}

static bool same_ota(loom450_snapshot_t a, loom450_snapshot_t b)
{
    return a.active_sequence == b.active_sequence && a.ota == b.ota &&
           a.running_addr == b.running_addr && a.boot_addr == b.boot_addr;
}

loom453_result_t loom453_observe_recovery(const loom451_expected_image_t *expected,
                                         uint8_t scratch[LOOM452_PAGE_SIZE])
{
    if (!expected || !scratch) return (loom453_result_t){.status = LOOM453_BAD_ARGUMENT};
    loom451_capture_t before = loom451_read_recovery(expected);
    if (!observed(before))
        return (loom453_result_t){.status = LOOM453_OTA_BEFORE_UNAVAILABLE, .ota_status = before.status};
    const loom452_keys_t keys = loom452_read_sysmeta(scratch);
    if (keys.status != LOOM452_OK)
        return (loom453_result_t){.status = LOOM453_METADATA_UNAVAILABLE, .metadata_status = keys.status};
    const loom451_capture_t after = loom451_read_recovery(expected);
    if (!observed(after))
        return (loom453_result_t){.status = LOOM453_OTA_AFTER_UNAVAILABLE, .ota_status = after.status};
    if (!same_ota(before.snapshot, after.snapshot))
        return (loom453_result_t){.status = LOOM453_OTA_CHANGED};
    before.snapshot.last_good = keys.last_good;
    before.snapshot.target = keys.target;
    const loom450_observation_t state = loom450_observe(before.snapshot);
    return (loom453_result_t){
        .status = state == LOOM450_OBSERVATION_UNKNOWN ? LOOM453_INCOMPLETE : LOOM453_OBSERVED,
        .observation = state,
    };
}
