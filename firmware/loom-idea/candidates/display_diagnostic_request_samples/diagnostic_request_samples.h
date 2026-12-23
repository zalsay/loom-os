#pragma once

#include "../display_diagnostic_path/diagnostic_path.h"
#include "../display_diagnostic_stack/diagnostic_stack.h"

typedef struct {
    uint32_t request_id;
    loom_diag_stack_point_t before;
    loom_diag_stack_point_t after;
    loom_diag_path_sample_t points[LOOM_PATH_COUNT];
} loom_diag_request_samples_t;

/* Passive, local read of both kinds of samples from the one completed
 * mailbox request. Failure clears the output; zero hits means no observation.
 * The watermark is lifetime minimum free bytes, not per-request usage. */
int loom_diag_request_samples_read(uint32_t request_id, loom_diag_request_samples_t *out);
