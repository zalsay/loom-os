#include "cycle.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static bool valid(uint32_t budget)
{
    return budget && budget <= LOOM_OWNER_MAX_BUDGET_MS;
}

static bool observe(loom_cycle_receipt_t *out)
{
    out->status_result = loom_display_status(&out->adapter);
    return out->status_result == LOOM_OK;
}

int loom_display_owner_cycle(uintptr_t owner, loom_cycle_budget_t budget,
                             loom_cycle_receipt_t *out)
{
    if (!out || !owner || owner != (uintptr_t)xTaskGetCurrentTaskHandle() ||
        !valid(budget.init_ms) || !valid(budget.probe_ms) || !valid(budget.close_ms))
        return LOOM_INVALID;
    *out = (loom_cycle_receipt_t) {
        .operation_result = LOOM_NOT_READY, .close_result = LOOM_NOT_READY,
        .disposition = LOOM_CYCLE_UNOBSERVED,
    };

    /* Never acquire or take over an adapter already used by another cycle. */
    out->status_result = loom_display_status(&out->adapter);
    if (out->status_result != LOOM_NOT_READY) {
        int status = out->status_result;
        out->adapter = (loom_display_report_t){0}; /* not this cycle's state */
        return out->operation_result = status == LOOM_OK ? LOOM_DUPLICATE : status;
    }

    out->init_called = true;
    out->operation_result = loom_display_init(budget.init_ms);
    if (!observe(out))
        return out->operation_result == LOOM_OK ?
            (out->operation_result = out->status_result) : out->operation_result;

    if (out->operation_result == LOOM_OK) {
        if (out->adapter.session_owned && !out->adapter.quarantined &&
            out->adapter.capabilities == LOOM_OWNER_DISPLAY_TOUCH) {
            out->observed_capabilities = out->adapter.capabilities;
            out->probe_called = true;
            out->operation_result =
                loom_display_probe(LOOM_TEST_UI_TOUCH_READY, budget.probe_ms);
            if (!observe(out))
                return out->operation_result == LOOM_OK ?
                    (out->operation_result = out->status_result) : out->operation_result;
            if (out->operation_result == LOOM_OK && out->adapter.result != LOOM_OK)
                out->operation_result = out->adapter.result;
        } else {
            out->operation_result = out->adapter.result != LOOM_OK ?
                out->adapter.result : LOOM_NOT_READY;
        }
    }

    if (!out->adapter.open_attempted) {
        out->disposition = LOOM_CYCLE_NO_OPEN;
    } else if (!out->adapter.session_owned) {
        /* An open error (even with NULL) does not prove rollback completed. */
        out->disposition = LOOM_CYCLE_OPEN_UNCERTAIN;
    } else {
        out->disposition = LOOM_CYCLE_SESSION_RETAINED;
        out->close_called = true;
        /* Cleanup has its own budget, including after a late init/probe.
         * Preserve the first operation error and never repeat close. */
        out->close_result = loom_display_close(budget.close_ms);
        if (!observe(out)) {
            out->disposition = LOOM_CYCLE_UNOBSERVED;
        } else if (out->adapter.service_close_ok && !out->adapter.session_owned) {
            out->disposition = LOOM_CYCLE_CLOSE_ACK_ONLY;
        }
    }
    if (out->operation_result != LOOM_OK) return out->operation_result;
    if (out->close_called && out->close_result != LOOM_OK) return out->close_result;
    return LOOM_NOT_READY; /* never publish capability or verified readiness */
}
