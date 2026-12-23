#pragma once
#include "loom_display.h"

typedef enum {
    LOOM_CYCLE_UNOBSERVED,
    LOOM_CYCLE_NO_OPEN,
    LOOM_CYCLE_OPEN_UNCERTAIN,
    LOOM_CYCLE_SESSION_RETAINED,
    LOOM_CYCLE_CLOSE_ACK_ONLY,
} loom_cycle_disposition_t;

typedef struct {
    uint32_t init_ms, probe_ms, close_ms;
} loom_cycle_budget_t;

typedef struct {
    int operation_result, close_result, status_result;
    uint32_t observed_capabilities; /* Diagnostic only, never published. */
    bool init_called, probe_called, close_called;
    loom_cycle_disposition_t disposition;
    loom_display_report_t adapter;
} loom_cycle_receipt_t;

/* For a dedicated app owner task, not RPC, callbacks or ISRs. The caller must
 * keep that task alive for the adapter's lifetime. No baseline is started.
 * Bounded input budgets are cooperative, not cancellation of a stuck call.
 * A successful init/probe followed by acknowledged close still returns
 * LOOM_NOT_READY: session retirement is not verified resource release. */
int loom_display_owner_cycle(uintptr_t owner, loom_cycle_budget_t budget,
                             loom_cycle_receipt_t *out);
