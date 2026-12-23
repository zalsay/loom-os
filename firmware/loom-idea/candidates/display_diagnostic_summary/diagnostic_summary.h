#pragma once
#include "bootstrap.h"
#include <stddef.h>

/* Formatting only: does not invoke diagnostics or make an ownership/cleanup
 * claim. A non-NULL receipt is a fresh snapshot for this diagnostic_result.
 * NULL means no snapshot. Buffer must not alias the receipt. Returns the line
 * length or -1 (a nonempty-size output is then an empty string). */
enum { LOOM_DIAGNOSTIC_SUMMARY_MAX = 320 };
int loom_display_diagnostic_summary(char *output, size_t capacity, int diagnostic_result,
                                    const loom_baseline_close_receipt_t *receipt);
