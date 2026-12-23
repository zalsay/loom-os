#pragma once
#include <stdbool.h>
#include <stdint.h>

/* All functions are serialized by the transport adapter. No Lua/LVGL calls here. */
enum { LOOM_OK = 0, LOOM_INVALID = 1, LOOM_BUSY = 2,
       LOOM_UNSUPPORTED = 3, LOOM_NOT_READY = 4, LOOM_EXPIRED = 5,
       LOOM_FAILED = 6, LOOM_DUPLICATE = 7 };
enum { LOOM_OP_START = 1, LOOM_OP_TEST = 2 };
enum { LOOM_TEST_LUA_SMOKE = 1, LOOM_TEST_UI_TOUCH_READY = 2 };
enum { LOOM_JOB_NONE = 0, LOOM_JOB_QUEUED = 1, LOOM_JOB_RUNNING = 2,
       LOOM_JOB_SUCCEEDED = 3, LOOM_JOB_FAILED = 4 };
enum { LOOM_CAP_STORAGE = 1, LOOM_CAP_LUA = 2,
       LOOM_CAP_DISPLAY = 4, LOOM_CAP_TOUCH = 8, LOOM_REQUIRED_CAPS = 15 };

typedef struct {
    uint32_t id, request_id;
    uint64_t expires_ms;
    uint16_t operation, test_id;
    uint8_t state, result;
} loom_job_t;

typedef struct {
    uint32_t capabilities, sequence;
    bool start_attempted, submitted, runtime_verified, diagnostic_start_allowed;
    loom_job_t job;
} loom_control_t;

void loom_control_init(loom_control_t *control, uint32_t capabilities);
/* Configure once, before exposing RPC. Only the display/touch diagnostic
 * profile may admit one fixed START without full Runtime capabilities. */
void loom_control_set_diagnostic_start(loom_control_t *control, bool allowed);
int loom_control_submit(loom_control_t *control, uint32_t request_id,
                        uint16_t operation, uint16_t test_id,
                        uint64_t now_ms, uint32_t deadline_ms, uint32_t *job_id);
bool loom_control_take(loom_control_t *control, uint64_t now_ms, loom_job_t *job);
int loom_control_finish(loom_control_t *control, uint32_t job_id, int result);
/* Only the Runtime owner may report verified launcher + real UI/touch readiness. */
int loom_control_verify_runtime(loom_control_t *control);
