#ifndef LOOM450_COMMIT_POLICY_H
#define LOOM450_COMMIT_POLICY_H

#include <stdbool.h>
#include <stdint.h>

#define LOOM450_MAIN_APP_ADDR UINT32_C(0x210000)

typedef enum {
    LOOM450_UNREAD,       /* Read error is not an empty value. */
    LOOM450_ABSENT,
    LOOM450_PRESENT,
} loom450_key_state_t;

typedef struct {
    loom450_key_state_t state;
    uint32_t value;
} loom450_key_t;

typedef enum {
    LOOM450_OTA_UNKNOWN,
    LOOM450_OTA_PENDING,
    LOOM450_OTA_VALID,
    LOOM450_OTA_OTHER,
} loom450_ota_state_t;

typedef struct {
    /* Caller must independently verify the running image against the same
     * freshly authorized Launcher trial, not just the slot address. */
    bool expected_image;
    uint32_t running_addr, boot_addr;
    /* From the active CRC-validated otadata record, NOT the first record
     * matching the slot: both sectors can describe ota_0 in this layout. */
    uint32_t active_sequence;
    loom450_ota_state_t ota;
    loom450_key_t last_good, target;
} loom450_snapshot_t;

typedef enum {
    LOOM450_OBSERVATION_UNKNOWN,
    LOOM450_CONFLICT,
    LOOM450_PENDING,
    LOOM450_REPAIR_NEEDED,
    LOOM450_CONSISTENT,
} loom450_observation_t;

typedef enum {
    LOOM450_NONE,
    LOOM450_CONFIRM_ONCE,       /* Stock OTA then Recovery metadata. */
    LOOM450_REPAIR_METADATA,    /* Only the Recovery metadata, never OTA. */
} loom450_action_t;

typedef enum {
    LOOM450_WRITE_UNVERIFIED,
    LOOM450_PARTIAL_COMMIT,
    LOOM450_WRITE_FAILED,       /* API reported failure; do not publish HEALTHY. */
    LOOM450_WRITE_VERIFIED,
} loom450_result_t;

loom450_observation_t loom450_observe(loom450_snapshot_t);
/* A plan is not authority: caller must separately consume a live explicit
 * request and serialize this read with the sanctioned write. No auto-repair. */
loom450_action_t loom450_plan(loom450_snapshot_t, loom450_action_t requested);
/* Read back after the API returns, including when the API returns an error. */
loom450_result_t loom450_result(loom450_action_t attempted, bool api_ok,
                               loom450_snapshot_t before, loom450_snapshot_t after);

#endif
