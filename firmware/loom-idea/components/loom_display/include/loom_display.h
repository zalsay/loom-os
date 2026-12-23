#pragma once
#include "loom_owner.h"

/* Process-lifetime singleton, no reset/rebind. First valid init binds the current
 * FreeRTOS task. Calls are nonblocking-admitted; backend calls may block. Never
 * call from an ISR. This adapter does NOT cold-start a baseline or verify UI. */
typedef struct {
    int policy_state, result, backend_error, close_result, close_backend_error;
    uint32_t capabilities;
    uint16_t width, height;
    bool open_attempted, session_owned, uncertain_handle, close_attempted;
    bool service_close_ok, quarantined, closed;
    bool resources_released_verified, runtime_verified;
    const char *last_stage;
} loom_display_report_t;

int loom_display_init(uint32_t budget_ms);
/* Load a small owner-generated status screen into the already-open LVGL
 * session. This is a visible wiring diagnostic, not the Loom Launcher. */
int loom_display_render_diagnostic(uint32_t budget_ms);
int loom_display_probe(uint16_t test_id, uint32_t budget_ms);
/* At most one close call. After touching open(), even ESP_OK only acknowledges
 * the upstream API: teardown errors are hidden upstream, so quarantine remains
 * and this returns NOT_READY, not a complete-release success receipt. */
int loom_display_close(uint32_t budget_ms);
/* Same owner only. Polls clock rollback, copies no raw session pointer. */
int loom_display_status(loom_display_report_t *report);
