#pragma once
#include "../display_diagnostic_mailbox/diagnostic_mailbox.h"

typedef struct {
    uintptr_t sp;
    uint32_t lifetime_min_free_bytes;
} loom_diag_stack_point_t;

typedef struct {
    uint32_t request_id;
    loom_diag_stack_point_t before;
    loom_diag_stack_point_t after;
} loom_diag_stack_record_t;

/* Local test data only. A matching completed request copies both observed
 * boundary samples; other reads return an error with a cleared result.
 * Neither SP sample is the deepest SP, and neither watermark is per-call. */
int loom_diag_stack_read(uint32_t request_id, loom_diag_stack_record_t *out);
