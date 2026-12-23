#include "bootstrap.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include <stdatomic.h>

static atomic_uintptr_t claimed_owner;
/* All accesses below the claim are confined to the resident owner. */
static enum { NEW, STARTING, FRAME_ACK, FINISHED } state;
static const unsigned char producer_identity;
static display_service_present_producer_ops_t producer_ops;

static bool valid_budget(uint32_t ms)
{
    return ms && ms <= LOOM_OWNER_MAX_BUDGET_MS;
}

static bool is_current_owner(uintptr_t owner)
{
    return owner && owner == (uintptr_t)xTaskGetCurrentTaskHandle();
}

static bool same_binding(loom_baseline_binding_t a, loom_baseline_binding_t b)
{
    return a.owner == b.owner && a.producer == b.producer &&
           a.presenter == b.presenter && a.generation == b.generation;
}

int loom_baseline_start(uintptr_t owner, uint32_t budget_ms,
                        const loom_baseline_renderer_t *renderer,
                        loom_baseline_start_receipt_t *out)
{
    if (!is_current_owner(owner) || !valid_budget(budget_ms) || !renderer ||
        !renderer->handoff_ops || !renderer->handoff_ops->quiesce ||
        !renderer->handoff_ops->activate || !renderer->start_and_wait || !out)
        return LOOM_INVALID;

    uintptr_t vacant = 0;
    if (!atomic_compare_exchange_strong(&claimed_owner, &vacant, owner))
        return vacant == owner ? LOOM_DUPLICATE : LOOM_INVALID;
    state = STARTING;
    *out = (loom_baseline_start_receipt_t){
        .stage = LOOM_BASELINE_ISOLATED,
        .registration_result = ESP_ERR_INVALID_STATE,
        .renderer_result = ESP_ERR_INVALID_STATE,
    };
    int64_t start = esp_timer_get_time();
    if (start < 0) return LOOM_NOT_READY;
    int64_t limit_us = (int64_t)budget_ms * 1000;

    producer_ops = *renderer->handoff_ops;
    const display_service_present_producer_t producer = {
        .identity = &producer_identity, .ops = &producer_ops, .ctx = renderer->ctx,
    };
    loom_baseline_binding_t binding = { .owner = owner, .producer = producer.identity };
    esp_lcd_touch_handle_t touch = NULL;
    out->registration_attempted = true;
    out->registration_result = display_service_presenter_start_baseline(
        &producer, &binding.presenter, &touch, &binding.generation);
    out->initial_generation = binding.generation;
    if (out->registration_result != ESP_OK || !binding.presenter || !binding.generation)
        return LOOM_NOT_READY;

    int64_t registered = esp_timer_get_time();
    if (registered < start) return LOOM_NOT_READY;
    int64_t remaining_ms = (limit_us - (registered - start)) / 1000;
    if (remaining_ms <= 0) return LOOM_EXPIRED;

    loom_first_frame_t frame = {0};
    out->renderer_called = true;
    out->renderer_result = renderer->start_and_wait(renderer->ctx, &binding, touch,
                                                     (uint32_t)remaining_ms, &frame);
    int64_t finished = esp_timer_get_time();
    if (out->renderer_result != ESP_OK || finished < registered) return LOOM_NOT_READY;
    if (finished - start >= limit_us) return LOOM_EXPIRED;
    if (!frame.full_frame_completed || !same_binding(binding, frame.binding))
        return LOOM_NOT_READY;
    out->stage = LOOM_BASELINE_FIRST_FRAME_ACK;
    state = FRAME_ACK;
    return LOOM_OK;
}

int loom_baseline_diagnose(uintptr_t owner, loom_cycle_budget_t budget,
                           loom_baseline_close_receipt_t *out)
{
    if (!is_current_owner(owner) || !out || !valid_budget(budget.init_ms) ||
        !valid_budget(budget.probe_ms) || !valid_budget(budget.close_ms))
        return LOOM_INVALID;
    uintptr_t claimed = atomic_load(&claimed_owner);
    if (claimed != owner) return claimed ? LOOM_INVALID : LOOM_NOT_READY;
    if (state != FRAME_ACK) return state == FINISHED ? LOOM_DUPLICATE : LOOM_NOT_READY;
    state = FINISHED; /* Consume before calling the service, including reentrancy. */
    *out = (loom_baseline_close_receipt_t){ .stage = LOOM_BASELINE_ISOLATED };
    int result = loom_display_owner_cycle(owner, budget, &out->cycle);
    if (out->cycle.disposition == LOOM_CYCLE_NO_OPEN) {
        out->stage = LOOM_BASELINE_NO_EXCLUSIVE_OPEN;
    } else {
        out->missing_proofs = LOOM_BASELINE_MISSING_COMMITTED_LEASE |
                              LOOM_BASELINE_MISSING_TOUCH_DRAIN |
                              LOOM_BASELINE_MISSING_APP_CLEANUP;
        /* No call to presenter_validate: it also accepts a pending lease.
         * Likewise, status/idle or CLOSE_ACK_ONLY cannot promote this. */
        if (out->cycle.disposition == LOOM_CYCLE_CLOSE_ACK_ONLY &&
            out->cycle.close_called && out->cycle.adapter.service_close_ok &&
            !out->cycle.adapter.session_owned && out->cycle.close_result == LOOM_NOT_READY)
            out->stage = LOOM_BASELINE_CLOSE_ACK_ONLY;
    }
    return result == LOOM_OK ? LOOM_NOT_READY : result;
}
