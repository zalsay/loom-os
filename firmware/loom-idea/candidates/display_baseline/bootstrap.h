#pragma once
#include "../display_owner_cycle/cycle.h"
#include "display_service.h"

typedef struct {
    uintptr_t owner;
    const void *producer;
    esp_display_presenter_t *presenter;
    uint32_t generation;
} loom_baseline_binding_t;

typedef struct {
    loom_baseline_binding_t binding;
    bool full_frame_completed;
} loom_first_frame_t;

typedef struct {
    /* Application-owned callbacks and ctx must remain valid for the
     * process lifetime, even if bootstrap fails after registration. */
    const display_service_present_producer_ops_t *handoff_ops;
    void *ctx;
    /* Invoked by the owner; rendezvous with the renderer as needed. Return
     * a receipt only for an observed full-frame completion, not submission.
     * Neither the borrowed presenter/touch nor out may be freed by callee;
     * binding and out are stack-backed and must not escape this call. */
    esp_err_t (*start_and_wait)(void *ctx, const loom_baseline_binding_t *binding,
                               esp_lcd_touch_handle_t touch, uint32_t budget_ms,
                               loom_first_frame_t *out);
} loom_baseline_renderer_t;

typedef enum {
    LOOM_BASELINE_UNOBSERVED,
    LOOM_BASELINE_FIRST_FRAME_ACK,
    LOOM_BASELINE_NO_EXCLUSIVE_OPEN,
    LOOM_BASELINE_CLOSE_ACK_ONLY,
    LOOM_BASELINE_ISOLATED,
} loom_baseline_stage_t;

enum {
    LOOM_BASELINE_MISSING_COMMITTED_LEASE = 1u << 0,
    LOOM_BASELINE_MISSING_TOUCH_DRAIN = 1u << 1,
    LOOM_BASELINE_MISSING_APP_CLEANUP = 1u << 2,
};

typedef struct {
    loom_baseline_stage_t stage;
    bool registration_attempted, renderer_called;
    esp_err_t registration_result, renderer_result;
    uint32_t initial_generation; /* Not the post-close generation. */
} loom_baseline_start_receipt_t;

typedef struct {
    loom_baseline_stage_t stage;
    uint32_t missing_proofs;
    loom_cycle_receipt_t cycle;
} loom_baseline_close_receipt_t;

/* Unwired candidate: dedicated resident task, process-lifetime singleton.
 * Only the caller may register/transfer the service during this lifecycle;
 * no independent clients, observers that initiate handoffs, RPCs or ISRs.
 * Time budgets are cooperative, not preemption. Once a valid start claims
 * the singleton there is no retry, takeover or teardown in this API. */
int loom_baseline_start(uintptr_t owner, uint32_t budget_ms,
                        const loom_baseline_renderer_t *renderer,
                        loom_baseline_start_receipt_t *out);

/* At most one call after the renderer's initial receipt. Never publishes
 * resource retirement or Runtime readiness: the frozen service has no
 * owner/generation-bound committed-return/drain/cleanup receipt. */
int loom_baseline_diagnose(uintptr_t owner, loom_cycle_budget_t budget,
                           loom_baseline_close_receipt_t *out);
