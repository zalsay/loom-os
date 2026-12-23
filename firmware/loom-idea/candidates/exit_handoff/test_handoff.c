#include "handoff.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

static const lh_key key = {3, 7, 11};

typedef struct {
    int calls;
    int result;
    bool resources_held;
    lh_handoff *reenter;
} backend;

static int cleanup(void *arg)
{
    backend *b = arg;
    assert(b->resources_held);
    ++b->calls;
    if (b->reenter) {
        lh_view v;
        assert(lh_read(b->reenter, key, &v) == LH_OK);
        assert(v.phase == LH_CLEANING && v.execution_stopped && !v.resources_released);
        assert(lh_run_cleanup(b->reenter, key, cleanup, b) == LH_BUSY);
        assert(lh_take_vm_close(b->reenter, key) == LH_BUSY);
        assert(lh_note_stopped(b->reenter, key, -42) == LH_BUSY);
        assert(lh_note_drain(b->reenter, key, LH_FULL_DRAIN, -41) == LH_BUSY);
        assert(lh_init(b->reenter, key) == LH_ALREADY);
    }
    if (b->result == 0) b->resources_held = false;
    return b->result;
}

static lh_view view(const lh_handoff *h)
{
    lh_view result;
    assert(lh_read(h, key, &result) == LH_OK);
    return result;
}

static void stop(lh_handoff *h, int code)
{
    assert(lh_note_stopped(h, key, code) == LH_OK);
    const lh_view v = view(h);
    assert(v.phase == LH_WAIT_DRAIN && v.execution_stopped && v.execution_result == code);
    assert(!v.resources_released && !v.vm_close_claimed && v.failure_stage == LH_FAILED_NONE);
}

static void drain(lh_handoff *h)
{
    assert(lh_note_drain(h, key, LH_FULL_DRAIN, 0) == LH_OK);
    assert(view(h).phase == LH_DRAINED && !view(h).resources_released);
    assert(lh_take_vm_close(h, key) == LH_PENDING);
}

static void released(lh_handoff *h, backend *b)
{
    const lh_view v = view(h);
    assert(v.phase == LH_RELEASED && v.execution_stopped && v.resources_released);
    assert(!v.vm_close_claimed && v.handoff_error == 0 && v.failure_stage == LH_FAILED_NONE);
    assert(b->calls == 1 && !b->resources_held);
    assert(lh_take_vm_close(h, key) == LH_OK);
    assert(view(h).vm_close_claimed);
    assert(lh_take_vm_close(h, key) == LH_ALREADY);
}

static void stale(lh_handoff *h, backend *b, lh_key bad)
{
    lh_view untouched = {.phase = LH_RELEASED, .resources_released = true, .execution_result = -222};
    assert(lh_note_stopped(h, bad, 99) == LH_STALE);
    assert(lh_note_drain(h, bad, LH_FULL_DRAIN, 0) == LH_STALE);
    assert(lh_run_cleanup(h, bad, cleanup, b) == LH_STALE);
    assert(lh_take_vm_close(h, bad) == LH_STALE);
    assert(lh_read(h, bad, &untouched) == LH_STALE);
    assert(untouched.phase == LH_RELEASED && untouched.resources_released && untouched.execution_result == -222);
    assert(view(h).execution_result == -9 && view(h).phase == LH_DRAINED);
    assert(b->calls == 0 && b->resources_held);
    assert(lh_run_cleanup(h, key, cleanup, b) == LH_OK);
    assert(lh_take_vm_close(h, bad) == LH_STALE);
    released(h,b);
}

int main(int argc, char **argv)
{
    assert(argc == 2);
    const char *name = argv[1];
    lh_handoff h = {0};
    backend b = {.resources_held = true};
    if (!strcmp(name, "invalid_arguments")) {
        lh_view out = {.phase = LH_RELEASED};
        assert(lh_init(NULL, key) == LH_INVALID);
        assert(lh_init(&h, (lh_key){0, 7, 11}) == LH_INVALID);
        assert(lh_init(&h, (lh_key){3, 0, 11}) == LH_INVALID);
        assert(lh_init(&h, (lh_key){3, 7, 0}) == LH_INVALID);
        assert(lh_read(&h, key, &out) == LH_INVALID && out.phase == LH_RELEASED);
        assert(lh_run_cleanup(&h, key, cleanup, &b) == LH_INVALID);
        assert(lh_init(&h, key) == LH_OK);
        assert(lh_read(&h, key, NULL) == LH_INVALID);
        stop(&h, 0); drain(&h);
        assert(lh_run_cleanup(&h, key, NULL, &b) == LH_INVALID);
        assert(view(&h).phase == LH_DRAINED && b.calls == 0);
    } else {
        assert(lh_init(&h, key) == LH_OK);
        assert(view(&h).phase == LH_RUNNING && !view(&h).execution_stopped);
        if (!strcmp(name, "successful_handoff")) {
            stop(&h, 0); drain(&h);
            assert(lh_run_cleanup(&h, key, cleanup, &b) == LH_OK);
            released(&h,&b);
        } else if (!strcmp(name, "stop_is_not_release")) {
            assert(lh_note_drain(&h, key, LH_FULL_DRAIN, 0) == LH_PENDING);
            assert(lh_run_cleanup(&h, key, cleanup, &b) == LH_PENDING);
            stop(&h, -9);
            assert(lh_take_vm_close(&h, key) == LH_PENDING);
            assert(lh_run_cleanup(&h, key, cleanup, &b) == LH_PENDING);
            assert(view(&h).phase == LH_WAIT_DRAIN && b.calls == 0 && b.resources_held);
        } else if (!strcmp(name, "all_fences_required")) {
            stop(&h, 0);
            for (unsigned partial = 0; partial < LH_FULL_DRAIN; ++partial) {
                assert(lh_note_drain(&h, key, partial, 0) == LH_PENDING);
                assert(lh_run_cleanup(&h, key, cleanup, &b) == LH_PENDING);
                assert(lh_take_vm_close(&h, key) == LH_PENDING);
            }
            assert(b.calls == 0 && b.resources_held);
            drain(&h);
            assert(lh_run_cleanup(&h, key, cleanup, &b) == LH_OK);
            released(&h,&b);
        } else if (!strcmp(name, "unknown_fence_rejected")) {
            stop(&h, 0);
            assert(lh_note_drain(&h, key, LH_FULL_DRAIN | 8u, 0) == LH_INVALID);
            assert(view(&h).phase == LH_WAIT_DRAIN && b.calls == 0);
        } else if (!strcmp(name, "drain_failure_is_sticky")) {
            stop(&h, -9);
            assert(lh_note_drain(&h, key, 0, -21) == LH_BLOCKED);
            assert(lh_note_drain(&h, key, LH_FULL_DRAIN, 0) == LH_BLOCKED);
            assert(lh_run_cleanup(&h, key, cleanup, &b) == LH_BLOCKED);
            assert(lh_take_vm_close(&h, key) == LH_BLOCKED);
            assert(lh_init(&h, key) == LH_ALREADY);
            const lh_view v = view(&h);
            assert(v.phase == LH_QUARANTINED && v.execution_stopped && !v.resources_released);
            assert(v.failure_stage == LH_FAILED_DRAIN && v.execution_result == -9 && v.handoff_error == -21);
            assert(b.calls == 0 && b.resources_held);
        } else if (!strcmp(name, "cleanup_failure_keeps_error")) {
            stop(&h, -9); drain(&h); b.result = -31;
            assert(lh_run_cleanup(&h, key, cleanup, &b) == LH_BLOCKED);
            assert(lh_note_stopped(&h, key, 0) == LH_BLOCKED);
            assert(lh_take_vm_close(&h, key) == LH_BLOCKED);
            b.result = 0;
            assert(lh_run_cleanup(&h, key, cleanup, &b) == LH_BLOCKED);
            const lh_view v = view(&h);
            assert(v.phase == LH_QUARANTINED && v.failure_stage == LH_FAILED_CLEANUP);
            assert(v.execution_stopped && !v.resources_released && !v.vm_close_claimed);
            assert(v.execution_result == -9 && v.handoff_error == -31);
            assert(b.calls == 1 && b.resources_held);
        } else if (!strcmp(name, "reentrant_cleanup_blocked")) {
            stop(&h, -9); drain(&h); b.reenter = &h;
            assert(lh_run_cleanup(&h, key, cleanup, &b) == LH_OK);
            assert(view(&h).execution_result == -9);
            released(&h,&b);
        } else if (!strcmp(name, "stale_owner")) {
            stop(&h, -9); drain(&h); stale(&h,&b,(lh_key){4, 7, 11});
        } else if (!strcmp(name, "stale_generation")) {
            stop(&h, -9); drain(&h); stale(&h,&b,(lh_key){3, 6, 11});
        } else if (!strcmp(name, "stale_request")) {
            stop(&h, -9); drain(&h); stale(&h,&b,(lh_key){3, 7, 10});
        } else if (!strcmp(name, "duplicates_do_not_repeat")) {
            stop(&h, -9);
            assert(lh_note_stopped(&h, key, 1) == LH_ALREADY);
            drain(&h);
            assert(lh_note_drain(&h, key, LH_FULL_DRAIN, 0) == LH_ALREADY);
            assert(lh_run_cleanup(&h, key, cleanup, &b) == LH_OK);
            assert(lh_run_cleanup(&h, key, cleanup, &b) == LH_ALREADY);
            assert(view(&h).execution_result == -9);
            released(&h,&b);
        } else if (!strcmp(name, "initialization_is_one_shot")) {
            assert(lh_init(&h, (lh_key){3, 8, 12}) == LH_ALREADY);
            stop(&h, 0); drain(&h);
            assert(lh_run_cleanup(&h, key, cleanup, &b) == LH_OK);
            released(&h,&b);
            assert(lh_init(&h, key) == LH_ALREADY);
            assert(view(&h).resources_released && view(&h).vm_close_claimed);
        } else {
            assert(!"unknown scenario");
        }
    }
    printf("PASS %s\n", name);
    return 0;
}
