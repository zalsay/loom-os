#include "cycle.h"

/* Keep the frozen leaf fakes and existing adapter assertions in one fixture.
 * Each invocation uses a fresh process; no singleton-reset hook. */
#define main legacy_adapter_test
#include "../../tests/test_display_adapter.c"
#undef main

static const loom_cycle_budget_t budget = {100, 100, 100};

int main(int argc, char **argv)
{
    if (argc == 3 && strcmp(argv[1], "legacy") == 0)
        return legacy_adapter_test(argc - 1, argv + 1);
    assert(argc == 2);
    scenario = argv[1];
    loom_cycle_receipt_t out = {0};
    if (is("wrong_owner")) {
        assert(loom_display_owner_cycle(2, budget, &out) == LOOM_INVALID);
        assert(loom_display_owner_cycle(0, budget, &out) == LOOM_INVALID);
        assert(!opens && !closes && !out.init_called);
    } else if (is("invalid_budget")) {
        assert(loom_display_owner_cycle(1, (loom_cycle_budget_t){0,100,100}, &out) == LOOM_INVALID);
        assert(loom_display_owner_cycle(1, (loom_cycle_budget_t){100,10001,100}, &out) == LOOM_INVALID);
        assert(loom_display_owner_cycle(1, (loom_cycle_budget_t){100,100,0}, &out) == LOOM_INVALID);
        assert(loom_display_owner_cycle(1, budget, NULL) == LOOM_INVALID);
        assert(!opens && !closes && !out.init_called);
    } else if (is("already_active")) {
        assert(loom_display_init(100) == LOOM_OK);
        assert(loom_display_owner_cycle(1, budget, &out) == LOOM_DUPLICATE);
        assert(loom_display_owner_cycle(2, budget, &out) == LOOM_INVALID);
        assert(!locks && !closes && opens == 1 && !out.init_called);
        assert(status().session_owned);
    } else {
        int r = loom_display_owner_cycle(1, budget, &out);
        assert(out.init_called && !out.adapter.runtime_verified);
        assert(!out.adapter.resources_released_verified && !out.adapter.capabilities);
        assert(out.status_result == LOOM_OK && !held);
        if (is("happy")) {
            assert(r == LOOM_NOT_READY && out.operation_result == LOOM_OK);
            assert(out.close_result == LOOM_NOT_READY && out.disposition == LOOM_CYCLE_CLOSE_ACK_ONLY);
            assert(out.probe_called && out.close_called && locks == 1 && unlocks == 1 && snapshots == 1);
            assert(out.observed_capabilities == LOOM_OWNER_DISPLAY_TOUCH && opens == 1 && closes == 1);
            assert(out.adapter.service_close_ok && out.adapter.quarantined && !out.adapter.session_owned);
        } else if (is("missing_baseline")) {
            assert(r == LOOM_NOT_READY && out.disposition == LOOM_CYCLE_NO_OPEN);
            assert(!opens && !closes && !out.probe_called && !out.close_called);
        } else if (is("open_error_null") || is("open_error_handle") || is("open_success_null")) {
            assert(r == LOOM_FAILED && out.disposition == LOOM_CYCLE_OPEN_UNCERTAIN);
            assert(out.adapter.uncertain_handle == is("open_error_handle"));
            assert(out.adapter.quarantined && !out.probe_called && !out.close_called);
            assert(opens == 1 && !closes && !infos);
        } else if (is("late_open") || is("late_lock") || is("info_error")) {
            assert(r == (is("info_error") ? LOOM_FAILED : LOOM_EXPIRED));
            assert(out.operation_result == r && out.adapter.result == r);
            assert(out.probe_called == is("late_lock") && out.close_called);
            assert(opens == 1 && closes == 1 && locks == (is("late_lock") ? 1 : 0));
            assert(locks == unlocks && !displays && !snapshots);
            assert(out.disposition == LOOM_CYCLE_CLOSE_ACK_ONLY && !out.adapter.session_owned);
        } else if (is("rollback_open")) {
            assert(r == LOOM_FAILED && out.close_result == LOOM_FAILED && out.close_called);
            assert(out.disposition == LOOM_CYCLE_SESSION_RETAINED && out.adapter.session_owned);
            assert(!out.probe_called && opens == 1 && !closes);
        } else if (is("close_error") || is("late_close")) {
            assert(out.operation_result == LOOM_OK && out.probe_called && out.close_called);
            assert(r == (is("close_error") ? LOOM_FAILED : LOOM_EXPIRED));
            assert(out.close_result == r && closes == 1 && out.adapter.quarantined);
            assert(out.adapter.session_owned == is("close_error"));
            assert(out.disposition == (is("close_error") ? LOOM_CYCLE_SESSION_RETAINED
                                                       : LOOM_CYCLE_CLOSE_ACK_ONLY));
        } else {
            assert(!"unknown scenario");
        }
        int opened = opens, closed = closes;
        assert(loom_display_owner_cycle(1, budget, &out) == LOOM_DUPLICATE);
        assert(opens == opened && closes == closed && !out.init_called);
    }
    printf("PASS cycle %s\n", scenario);
    return 0;
}
