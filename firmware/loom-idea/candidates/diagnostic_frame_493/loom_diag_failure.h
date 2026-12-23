#pragma once
#include <stddef.h>
#include <stdint.h>

/* Stable wire values. Append new values; do not renumber. */
enum {
    LOOM_PHASE_BSP_BRIDGE = 1, LOOM_PHASE_BOARD_MANAGER, LOOM_PHASE_NAND_OWNER,
    LOOM_PHASE_SYSTEM_VFS, LOOM_PHASE_CAP_INIT, LOOM_PHASE_JSON, LOOM_PHASE_STORAGE,
    LOOM_PHASE_LUA_REGISTER, LOOM_PHASE_CAP_START, LOOM_PHASE_LUA_PATH,
    LOOM_PHASE_PRESENTER, LOOM_PHASE_BASELINE_TOUCH, LOOM_PHASE_OWNER_INIT,
    LOOM_PHASE_BASELINE_CHECK, LOOM_PHASE_DISPLAY_OPEN, LOOM_PHASE_DISPLAY_INFO,
    LOOM_PHASE_TOUCH_REGISTERED, LOOM_PHASE_OWNER_STATUS, LOOM_PHASE_RENDER_ENTRY,
    LOOM_PHASE_RENDER_LOCK, LOOM_PHASE_SCREEN_CREATE, LOOM_PHASE_FRAME_ARM,
    LOOM_PHASE_SCREEN_LOAD, LOOM_PHASE_FRAME_POLL, LOOM_PHASE_FRAME_OWNER,
    LOOM_PHASE_FRAME_PREPARE, LOOM_PHASE_FRAME_FLUSH, LOOM_PHASE_FRAME_RASTER,
    LOOM_PHASE_FRAME_COMMIT,
};

enum {
    LOOM_REASON_ESP_ERROR = 1, LOOM_REASON_STATE, LOOM_REASON_MISSING,
    LOOM_REASON_DEADLINE, LOOM_REASON_CLOCK, LOOM_REASON_ALLOCATION,
    LOOM_REASON_RASTER, LOOM_REASON_RECEIPT,
};

typedef struct {
    uint8_t phase, reason;
    int32_t error; /* Only meaningful for ESP_ERROR; can be negative. */
} loom_diag_failure_t;

/* This is a write-once ledger, not the latest step. An unwind/timeout cannot
 * erase the first failure. Call only by the corresponding serialized owner. */
static inline void loom_diag_note(loom_diag_failure_t *first, uint8_t phase,
                                 uint8_t reason, int32_t error)
{
    if (first->phase || !phase || !reason ||
        (reason == LOOM_REASON_ESP_ERROR ? !error : error != 0)) return;
    *first = (loom_diag_failure_t){.phase = phase, .reason = reason, .error = error};
}

static inline void loom_diag_note_esp(loom_diag_failure_t *first, uint8_t phase,
                                     int32_t error)
{
    loom_diag_note(first, phase, LOOM_REASON_ESP_ERROR, error);
}
