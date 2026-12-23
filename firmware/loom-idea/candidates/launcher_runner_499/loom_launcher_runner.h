#pragma once

#include "loom_launcher_handoff.h"

enum {
    LOOM_LAUNCHER_UNRUN,
    LOOM_LAUNCHER_USER_EXIT,
    LOOM_LAUNCHER_STOPPED,
    LOOM_LAUNCHER_SCRIPT_FAILED,
};

typedef struct {
    int result;
    int lua_status;
    int outcome;
    bool vm_closed;
    bool vm_retained;
    loom_launcher_exit_t handoff;
} loom_launcher_run_t;

/* Manual, same display-owner task. No RPC, boot, HEALTHY, or OTA wiring.
 * UI and restoration have separate budgets. Clock checks are cooperative,
 * not cancellation of a C/LVGL call already in progress. */
int loom_launcher_run_once(uint64_t job, uint32_t ui_ms, uint32_t home_ms,
                           loom_launcher_run_t *out);
