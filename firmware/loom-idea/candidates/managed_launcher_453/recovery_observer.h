#ifndef LOOM453_RECOVERY_OBSERVER_H
#define LOOM453_RECOVERY_OBSERVER_H

#include "../managed_launcher_451/recovery_snapshot.h"
#include "../managed_launcher_452/sysmeta_reader.h"

typedef enum {
    LOOM453_BAD_ARGUMENT,
    LOOM453_OTA_BEFORE_UNAVAILABLE,
    LOOM453_METADATA_UNAVAILABLE,
    LOOM453_OTA_AFTER_UNAVAILABLE,
    LOOM453_OTA_CHANGED,
    LOOM453_INCOMPLETE,
    LOOM453_OBSERVED,
} loom453_status_t;

typedef struct {
    loom453_status_t status;
    loom450_observation_t observation;
    loom451_status_t ota_status;  /* meaningful for OTA_*_UNAVAILABLE */
    loom452_status_t metadata_status; /* meaningful for METADATA_UNAVAILABLE */
} loom453_result_t;

/* Diagnostic only, not a snapshot to reuse for a later write. Requires a
 * trusted immutable image identity and exclusive scratch, in task context
 * outside UI locks. Two reads bracket metadata but do not serialize writers. */
loom453_result_t loom453_observe_recovery(const loom451_expected_image_t *expected,
                                         uint8_t scratch[LOOM452_PAGE_SIZE]);

#endif
