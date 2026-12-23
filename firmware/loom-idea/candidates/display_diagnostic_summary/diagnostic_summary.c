#include "diagnostic_summary.h"
#include <inttypes.h>
#include <stdio.h>

static const char *result_name(int result)
{
    switch (result) {
    case LOOM_OK: return "ok";
    case LOOM_INVALID: return "invalid";
    case LOOM_BUSY: return "busy";
    case LOOM_UNSUPPORTED: return "unsupported";
    case LOOM_NOT_READY: return "not_ready";
    case LOOM_EXPIRED: return "expired";
    case LOOM_FAILED: return "failed";
    case LOOM_DUPLICATE: return "duplicate";
    default: return "unknown";
    }
}

static const char *classify(int result, const loom_baseline_close_receipt_t *receipt,
                            uint32_t *from, uint32_t *to)
{
    if (!receipt) return "not_observed";
    const loom_cycle_receipt_t *c = &receipt->cycle;
    const loom_display_report_t *a = &c->adapter;
    const bool any_generation = a->display_lease_returned || a->released_display_generation ||
                                a->baseline_display_generation;
    if (a->resources_released_verified || a->runtime_verified) return "report_inconsistent";
    switch (receipt->stage) {
    case LOOM_BASELINE_UNOBSERVED:
        return any_generation || c->close_called || a->close_attempted || a->service_close_ok
               ? "report_inconsistent" : "not_observed";
    case LOOM_BASELINE_NO_EXCLUSIVE_OPEN:
        return any_generation || c->close_called || a->close_attempted || a->open_attempted || a->service_close_ok
               ? "report_inconsistent" : "close_not_attempted";
    case LOOM_BASELINE_CLOSE_ACK_ONLY:
    case LOOM_BASELINE_ISOLATED:
        break;
    default:
        return "report_inconsistent";
    }
    if (!c->close_called) {
        return any_generation || a->close_attempted || a->service_close_ok || receipt->stage == LOOM_BASELINE_CLOSE_ACK_ONLY
               ? "report_inconsistent" : "close_not_attempted";
    }
    if (c->status_result != LOOM_OK)
        return any_generation || a->service_close_ok || receipt->stage == LOOM_BASELINE_CLOSE_ACK_ONLY
               ? "report_inconsistent" : "close_unobserved";
    const int expected = c->operation_result != LOOM_OK ? c->operation_result :
                         c->close_result != LOOM_OK ? c->close_result : LOOM_NOT_READY;
    if (!a->open_attempted || !a->close_attempted || !a->quarantined || a->closed ||
        a->capabilities || c->close_result != a->close_result ||
        result != expected || result == LOOM_OK)
        return "report_inconsistent";

    if (!a->service_close_ok) {
        if (any_generation || a->close_backend_error == ESP_OK ||
            receipt->stage != LOOM_BASELINE_ISOLATED || c->disposition != LOOM_CYCLE_SESSION_RETAINED ||
            !a->session_owned)
            return "report_inconsistent";
        return "close_failed";
    }
    if (a->close_backend_error != ESP_OK || a->session_owned || a->uncertain_handle ||
        c->disposition != LOOM_CYCLE_CLOSE_ACK_ONLY ||
        (c->close_result == LOOM_NOT_READY) != (receipt->stage == LOOM_BASELINE_CLOSE_ACK_ONLY) ||
        (c->close_result != LOOM_NOT_READY && c->close_result != LOOM_EXPIRED && c->close_result != LOOM_FAILED))
        return "report_inconsistent";
    if (!a->display_lease_returned)
        return any_generation ? "report_inconsistent" : "close_ack_only";
    const uint32_t first = a->released_display_generation;
    const uint32_t successor = first == UINT32_MAX ? 1u : first + 1u;
    if (!first || a->baseline_display_generation != successor) return "report_inconsistent";
    *from = first;
    *to = successor;
    return "historical_return";
}

int loom_display_diagnostic_summary(char *output, size_t capacity, int diagnostic_result,
                                    const loom_baseline_close_receipt_t *receipt)
{
    if (!output || !capacity) return -1;
    uint32_t from = 0, to = 0;
    const char *display = classify(diagnostic_result, receipt, &from, &to);
    const int n = snprintf(output, capacity,
        "IDEA result=%s(%d) display=%s generations=%" PRIu32 "->%" PRIu32
        " operation=%d close=%d backend=%d current_owner=unverified touch_drain=unverified"
        " app_cleanup=unverified resources=unverified runtime=unverified",
        result_name(diagnostic_result), diagnostic_result, display, from, to,
        receipt ? receipt->cycle.operation_result : LOOM_NOT_READY,
        receipt ? receipt->cycle.close_result : LOOM_NOT_READY,
        receipt ? receipt->cycle.adapter.close_backend_error : 0);
    if (n < 0 || (size_t)n >= capacity) {
        output[0] = '\0';
        return -1;
    }
    return n;
}
