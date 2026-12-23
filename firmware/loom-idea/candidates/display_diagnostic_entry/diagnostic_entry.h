#pragma once
#include "../display_diagnostic_summary/diagnostic_summary.h"

typedef struct {
    int diagnostic_result;
    int summary_length;
} loom_diagnostic_output_t;

/* Explicit owner-task diagnostic, not a boot hook or polling API. Calls
 * loom_baseline_diagnose at most once and formats only that call's output.
 * Invalid output (NULL or capacity < LOOM_DIAGNOSTIC_SUMMARY_MAX) is rejected
 * before diagnosis. A writable nonzero buffer is emptied on failure.
 * A negative summary_length does not replace the diagnosis result. */
loom_diagnostic_output_t loom_baseline_diagnose_with_summary(
    uintptr_t owner, loom_cycle_budget_t budget, char *output, size_t capacity);
