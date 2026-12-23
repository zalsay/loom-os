#include "diagnostic_mailbox.h"

#ifndef LOOM_IDEA_DIAG_TEST_PROFILE
#define LOOM_IDEA_DIAG_TEST_PROFILE 0
#endif
_Static_assert(LOOM_IDEA_DIAG_TEST_PROFILE == 0 || LOOM_IDEA_DIAG_TEST_PROFILE == 1,
               "diagnostic test profile must be 0 or 1");

static void clear_record(loom_diag_test_record_t *out)
{
    if (out) {
        out->request_id = 0;
        out->diagnostic_result = LOOM_NOT_READY;
        out->summary_length = -1;
        out->summary[0] = '\0';
    }
}

#if LOOM_IDEA_DIAG_TEST_PROFILE
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include <stdatomic.h>

/* Single lifetime, no reset or recycle. Release/acquire edges publish the
 * owner, then the request, then the completed immutable record. Threads only
 * read non-atomic payload after its publication. */
enum { UNBOUND, BINDING, IDLE, CLAIMING, PENDING, RUNNING, COMPLETE };
static atomic_uint phase;
static uintptr_t owner;
static loom_diag_test_record_t result;

int loom_diag_test_bind(const loom_baseline_start_receipt_t *start)
{
    if (!start || start->stage != LOOM_BASELINE_FIRST_FRAME_ACK ||
        !start->registration_attempted || !start->renderer_called ||
        start->registration_result != ESP_OK || start->renderer_result != ESP_OK ||
        !start->initial_generation)
        return LOOM_INVALID;
    const uintptr_t current = (uintptr_t)xTaskGetCurrentTaskHandle();
    if (!current) return LOOM_INVALID;

    unsigned expected = UNBOUND;
    if (!atomic_compare_exchange_strong_explicit(&phase, &expected, BINDING,
                                                 memory_order_acq_rel, memory_order_acquire))
        return LOOM_DUPLICATE;
    owner = current;
    atomic_store_explicit(&phase, IDLE, memory_order_release);
    return LOOM_OK;
}

int loom_diag_test_request(uint32_t request_id)
{
    if (!request_id) return LOOM_INVALID;
    unsigned expected = IDLE;
    if (!atomic_compare_exchange_strong_explicit(&phase, &expected, CLAIMING,
                                                 memory_order_acq_rel, memory_order_acquire)) {
        if (expected < IDLE) return LOOM_NOT_READY;
        return expected == COMPLETE ? LOOM_DUPLICATE : LOOM_BUSY;
    }
    result.request_id = request_id;
    atomic_store_explicit(&phase, PENDING, memory_order_release);
    return LOOM_OK;
}

int loom_diag_test_owner_dispatch(void)
{
    unsigned expected = atomic_load_explicit(&phase, memory_order_acquire);
    if (expected == RUNNING) return LOOM_BUSY;
    if (expected == COMPLETE) return LOOM_DUPLICATE;
    if (expected != PENDING) return LOOM_NOT_READY;
    if ((uintptr_t)xTaskGetCurrentTaskHandle() != owner) return LOOM_INVALID;
    if (!atomic_compare_exchange_strong_explicit(&phase, &expected, RUNNING,
                                                 memory_order_acq_rel, memory_order_acquire))
        return expected == COMPLETE ? LOOM_DUPLICATE : LOOM_BUSY;

    const loom_diagnostic_output_t output = loom_baseline_diagnose_with_summary(
        owner, (loom_cycle_budget_t){100, 100, 100}, result.summary, sizeof(result.summary));
    result.diagnostic_result = output.diagnostic_result;
    result.summary_length = output.summary_length;
    atomic_store_explicit(&phase, COMPLETE, memory_order_release);
    return LOOM_OK;
}

int loom_diag_test_read(uint32_t request_id, loom_diag_test_record_t *out)
{
    clear_record(out);
    if (!out || !request_id) return LOOM_INVALID;
    if (atomic_load_explicit(&phase, memory_order_acquire) != COMPLETE) return LOOM_NOT_READY;
    if (request_id != result.request_id) return LOOM_INVALID;
    *out = result;
    return LOOM_OK;
}

#else
int loom_diag_test_bind(const loom_baseline_start_receipt_t *start)
{
    (void)start;
    return LOOM_UNSUPPORTED;
}

int loom_diag_test_request(uint32_t request_id)
{
    (void)request_id;
    return LOOM_UNSUPPORTED;
}

int loom_diag_test_owner_dispatch(void)
{
    return LOOM_UNSUPPORTED;
}

int loom_diag_test_read(uint32_t request_id, loom_diag_test_record_t *out)
{
    (void)request_id;
    clear_record(out);
    return LOOM_UNSUPPORTED;
}
#endif
