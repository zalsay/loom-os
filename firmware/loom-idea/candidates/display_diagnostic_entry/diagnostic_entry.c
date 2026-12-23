#include "diagnostic_entry.h"

loom_diagnostic_output_t loom_baseline_diagnose_with_summary(
    uintptr_t owner, loom_cycle_budget_t budget, char *output, size_t capacity)
{
    if (output && capacity) output[0] = '\0';
    if (!output || capacity < LOOM_DIAGNOSTIC_SUMMARY_MAX)
        return (loom_diagnostic_output_t){ LOOM_INVALID, -1 };

    loom_baseline_close_receipt_t receipt = { .stage = LOOM_BASELINE_UNOBSERVED };
    const int result = loom_baseline_diagnose(owner, budget, &receipt);
    /* Early returns leave the output untouched. In particular LOOM_NOT_READY
     * can also be paired with a real close receipt; the result alone is no
     * indication that a snapshot exists. */
    const loom_baseline_close_receipt_t *snapshot =
        receipt.stage == LOOM_BASELINE_UNOBSERVED ? NULL : &receipt;
    const int length = loom_display_diagnostic_summary(output, capacity, result, snapshot);
    return (loom_diagnostic_output_t){ result, length };
}
