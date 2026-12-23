#ifndef LOOM451_RECOVERY_SNAPSHOT_H
#define LOOM451_RECOVERY_SNAPSHOT_H

#include "../managed_launcher_450/commit_policy.h"

typedef struct {
    /* Trusted trial artifacts, never values supplied by a status RPC.
     * image_sha256 uses esp_partition_get_sha256 semantics (not ZIP/BIN hash).
     * elf_sha256 matches the running image's esp_app_desc_t.app_elf_sha256. */
    uint8_t image_sha256[32];
    uint8_t elf_sha256[32];
} loom451_expected_image_t;

typedef enum {
    LOOM451_EXPECTED_MISSING,
    LOOM451_LAYOUT_MISMATCH,
    LOOM451_SLOT_MISMATCH,
    LOOM451_IMAGE_READ_FAILED,
    LOOM451_IMAGE_MISMATCH,
    LOOM451_OTADATA_READ_FAILED,
    LOOM451_NO_ACTIVE_RECORD,
    LOOM451_OTA_STATE_UNSUPPORTED,
    LOOM451_RECOVERY_UNVERIFIED,
    LOOM451_OBSERVATION_CHANGED,
} loom451_status_t;

typedef struct {
    loom451_status_t status;
    loom450_snapshot_t snapshot;
} loom451_capture_t;

/* Call in task context, outside UI locks; this reads flash and may block.
 * Only OTA and image identity are observed; Recovery keys stay UNREAD.
 * A stable observation is not a transaction or write permit. */
loom451_capture_t loom451_read_recovery(const loom451_expected_image_t *expected);

#endif
