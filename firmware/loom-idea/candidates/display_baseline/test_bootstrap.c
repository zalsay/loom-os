#include "bootstrap.h"

#define main legacy_adapter_test
#include "../../tests/test_display_adapter.c"
#undef main

struct esp_display_presenter { int marker; };
static struct esp_display_presenter presenter, wrong_presenter;
static int registrations, frames, validates, handoff_calls;
static const loom_cycle_budget_t budget = {100, 100, 100};
static int context;

static esp_err_t quiesce(void *ctx, uint32_t ms)
{ (void)ctx; (void)ms; ++handoff_calls; return ESP_OK; }
static esp_err_t activate(void *ctx, esp_display_presenter_t *p, uint32_t gen)
{ (void)ctx; (void)p; (void)gen; ++handoff_calls; return ESP_OK; }

static const display_service_present_producer_ops_t ops = {quiesce, activate};
static display_service_present_producer_t registered;

esp_err_t display_service_presenter_start_baseline(
    const display_service_present_producer_t *p, esp_display_presenter_t **out,
    esp_lcd_touch_handle_t *touch, uint32_t *gen)
{
    ++registrations;
    assert(p->identity && p->ops->quiesce == quiesce && p->ops->activate == activate);
    assert(p->ctx == &context);
    registered = *p;
    *out = is("null_presenter") ? NULL : &presenter;
    *touch = NULL;
    *gen = is("zero_generation") ? 0 : 7;
    microseconds += 28000;
    if (is("late_register")) microseconds += 72000;
    if (is("clock_register")) microseconds -= 29000;
    return is("register_error") ? ESP_FAIL : ESP_OK;
}

/* A pending lease can validate even though it has not committed. The
 * production code must never use this positive answer for closure. */
bool display_service_presenter_validate(const void *producer, uint32_t gen)
{
    ++validates;
    return producer == registered.identity && gen == 9;
}

static esp_err_t start_renderer(void *ctx, const loom_baseline_binding_t *binding,
                                 esp_lcd_touch_handle_t touch, uint32_t ms,
                                 loom_first_frame_t *out)
{
    ++frames;
    assert(ctx == &context && !touch && ms == 72);
    assert(binding->owner == 1 && binding->producer == registered.identity &&
           binding->presenter == &presenter && binding->generation == 7);
    if (is("reentrant_start")) {
        loom_baseline_close_receipt_t pending = {0};
        loom_baseline_start_receipt_t start = {0};
        loom_baseline_renderer_t again = {&ops, ctx, start_renderer};
        assert(loom_baseline_diagnose(1, budget, &pending) == LOOM_NOT_READY);
        assert(loom_baseline_start(1, 100, &again, &start) == LOOM_DUPLICATE);
        assert(start.stage == LOOM_BASELINE_UNOBSERVED && !opens);
    }
    if (!is("missing_frame"))
        *out = (loom_first_frame_t){*binding, !is("submit_only")};
    if (is("wrong_generation")) ++out->binding.generation;
    if (is("wrong_identity")) out->binding.producer = &context;
    if (is("wrong_presenter")) out->binding.presenter = &wrong_presenter;
    if (is("wrong_frame_owner")) ++out->binding.owner;
    if (is("late_frame")) microseconds += 72000;
    if (is("clock_renderer")) --microseconds;
    return is("renderer_error") ? ESP_FAIL : ESP_OK;
}

int main(int argc, char **argv)
{
    assert(argc == 2);
    scenario = argv[1];
    loom_baseline_renderer_t renderer = {&ops, &context, start_renderer};
    loom_baseline_start_receipt_t start = {0};
    loom_baseline_close_receipt_t close = {0};
    assert(loom_baseline_diagnose(1, budget, &close) == LOOM_NOT_READY);
    if (is("invalid_start")) {
        loom_baseline_renderer_t invalid = renderer;
        invalid.start_and_wait = NULL;
        assert(loom_baseline_start(2, 100, &renderer, &start) == LOOM_INVALID);
        assert(loom_baseline_start(1, 0, &renderer, &start) == LOOM_INVALID);
        assert(loom_baseline_start(1, 10001, &renderer, &start) == LOOM_INVALID);
        assert(loom_baseline_start(1, 100, &invalid, &start) == LOOM_INVALID);
        assert(loom_baseline_start(1, 100, &renderer, NULL) == LOOM_INVALID);
        assert(!registrations && !frames && start.stage == LOOM_BASELINE_UNOBSERVED);
    }
    if (is("negative_clock")) microseconds = -1;
    int r = loom_baseline_start(1, 100, &renderer, &start);
    assert(registrations == !is("negative_clock") && start.registration_attempted == (registrations != 0));
    assert(start.initial_generation == (is("negative_clock") || is("zero_generation") ? 0u : 7u));
    assert(loom_baseline_start(1, 100, &renderer, &start) == LOOM_DUPLICATE);
    current_task = 2;
    assert(loom_baseline_start(2, 100, &renderer, &start) == LOOM_INVALID);
    assert(loom_baseline_diagnose(2, budget, &close) == LOOM_INVALID && !opens);
    current_task = 1;

    if (is("negative_clock") || is("register_error") || is("null_presenter") ||
        is("zero_generation") || is("late_register") || is("clock_register") ||
        is("missing_frame") || is("submit_only") || is("renderer_error") ||
        is("wrong_generation") || is("wrong_identity") || is("wrong_presenter") ||
        is("wrong_frame_owner") || is("late_frame") || is("clock_renderer")) {
        assert(start.stage == LOOM_BASELINE_ISOLATED);
        assert(r == (is("late_frame") || is("late_register") ? LOOM_EXPIRED : LOOM_NOT_READY));
        assert(frames == !(is("negative_clock") || is("register_error") || is("null_presenter") ||
                          is("zero_generation") || is("late_register") || is("clock_register")));
        assert(start.renderer_called == (frames != 0));
        assert(loom_baseline_diagnose(1, budget, &close) == LOOM_NOT_READY);
        assert(close.stage == LOOM_BASELINE_UNOBSERVED && !opens && !closes);
    } else {
        assert(r == LOOM_OK && start.stage == LOOM_BASELINE_FIRST_FRAME_ACK && frames == 1);
        assert(loom_baseline_diagnose(1, (loom_cycle_budget_t){0,100,100}, &close) == LOOM_INVALID);
        r = loom_baseline_diagnose(1, budget, &close);
        if (is("missing_baseline")) {
            assert(r == LOOM_NOT_READY && close.stage == LOOM_BASELINE_NO_EXCLUSIVE_OPEN);
            assert(!opens && !closes && !close.missing_proofs);
        } else {
            assert(opens == 1);
            assert(close.missing_proofs == (LOOM_BASELINE_MISSING_COMMITTED_LEASE |
                    LOOM_BASELINE_MISSING_TOUCH_DRAIN | LOOM_BASELINE_MISSING_APP_CLEANUP));
            if (is("close_error") || is("late_close") || is("open_error_null")) {
                assert(r == (is("late_close") ? LOOM_EXPIRED : LOOM_FAILED));
                assert(close.stage == LOOM_BASELINE_ISOLATED);
                assert(closes == !is("open_error_null"));
                assert(close.cycle.adapter.session_owned == is("close_error"));
            } else {
                assert(is("happy") || is("pending_return") || is("reentrant_start") ||
                       is("invalid_start") || is("info_error"));
                assert(r == (is("info_error") ? LOOM_FAILED : LOOM_NOT_READY));
                assert(close.stage == LOOM_BASELINE_CLOSE_ACK_ONLY && closes == 1);
                assert(close.cycle.adapter.quarantined && close.cycle.adapter.service_close_ok);
            }
            assert(!close.cycle.adapter.resources_released_verified && !close.cycle.adapter.runtime_verified);
        }
        int close_count = closes;
        assert(loom_baseline_diagnose(1, budget, &close) == LOOM_DUPLICATE && closes == close_count);
    }
    assert(!validates && !handoff_calls);
    if (is("pending_return")) assert(display_service_presenter_validate(registered.identity, 9));
    printf("PASS baseline %s\n", scenario);
    return 0;
}
