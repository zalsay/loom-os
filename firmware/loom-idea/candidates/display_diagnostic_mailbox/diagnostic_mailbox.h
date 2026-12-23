#pragma once
#include "../display_diagnostic_entry/diagnostic_entry.h"

typedef struct {
    uint32_t request_id;
    int diagnostic_result;
    int summary_length;
    char summary[LOOM_DIAGNOSTIC_SUMMARY_MAX];
} loom_diag_test_record_t;

/* Isolated test profile only. No call is registered with startup, RPC or a
 * timer. Without LOOM_IDEA_DIAG_TEST_PROFILE=1 all operations are disabled.
 * The application owner supplies its own completed baseline start receipt on
 * its task. This is a trusted local interface, not remote authorization. */
int loom_diag_test_bind(const loom_baseline_start_receipt_t *start);

/* Admit one nonzero request ID for the lifetime of this test instance.
 * This does not run the diagnostic. */
int loom_diag_test_request(uint32_t request_id);

/* Only the bound task may consume a pending request. LOOM_OK here means the
 * request was serviced, not that the diagnostic itself succeeded. */
int loom_diag_test_owner_dispatch(void);

/* Passive copy of the same immutable result by ID; no service/task call.
 * On failure, the request ID and text are cleared; length is -1. */
int loom_diag_test_read(uint32_t request_id, loom_diag_test_record_t *out);
