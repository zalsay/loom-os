#include "startup_check.h"

#include <assert.h>
#include <stdio.h>

static int slot, vm, session, display, root, pointer, foreign;
static const loom431_job_t job = {&slot, 7};
static const loom418_owner_t owner = {&vm, &session, &display, &root, &pointer, 9};
static const loom416_owner_t frame_owner = {&session, &display, &root, 9};

static void armed(loom431_trial_t *trial)
{
    assert(loom431_expect(trial, 11, job));
    assert(loom431_loaded(trial, job, &vm, true));
    assert(loom431_renderable(trial, job, owner, 100, 200));
}

static void completed(loom431_trial_t *trial)
{
    uint64_t epoch = loom431_frame_begin(trial, frame_owner);
    assert(epoch);
    assert(loom431_frame_done(trial, epoch, 10, 9, 10, 10, true));
}

int main(void)
{
    {
        loom431_trial_t trial = {0};
        loom462_startup_t check = LOOM462_PENDING;
        assert(!loom462_sample(&check, &trial, owner, 115));
        armed(&trial);
        assert(!loom462_sample(&check, &trial, owner, 120));
        assert(check == LOOM462_PENDING);
        puts("PASS no proof on boot, Lua load, or armed frame alone");

        completed(&trial);
        assert(!trial.proof.touch_dispatched);
        assert(loom462_sample(&check, &trial, owner, 125));
        assert(check == LOOM462_OBSERVED && trial.stage == LOOM431_OPEN);
        assert(!loom462_sample(&check, &trial, owner, 126));
        assert(trial.frame.ticket == 10);
        puts("PASS same live owner after frame + timed poll, once, without touch");
    }
    {
        loom431_trial_t trial = {0};
        loom462_startup_t check = LOOM462_PENDING;
        armed(&trial);
        completed(&trial);
        loom418_owner_t other = owner;
        other.vm = &foreign;
        assert(!loom462_sample(&check, &trial, other, 125));
        other = owner;
        other.generation++;
        assert(!loom462_sample(&check, &trial, other, 125));
        trial.frame.epoch++;
        assert(!loom462_sample(&check, &trial, owner, 125));
        assert(check == LOOM462_PENDING);
        puts("PASS rejects foreign VM, changed lease and unrelated frame");
    }
    {
        loom431_trial_t trial = {0};
        loom462_startup_t check = LOOM462_PENDING;
        armed(&trial);
        completed(&trial);
        loom431_job_revoked(&trial, job);
        assert(!loom462_sample(&check, &trial, owner, 130));
        puts("PASS revoked job cannot publish startup proof");
    }
    {
        loom431_trial_t trial = {0};
        loom462_startup_t check = LOOM462_PENDING;
        armed(&trial);
        completed(&trial);
        assert(!loom462_sample(&check, &trial, owner, 200));
        assert(check == LOOM462_FAILED);
        assert(!loom462_sample(&check, &trial, owner, 199));
        puts("PASS deadline is exclusive and terminal");
    }
    {
        loom431_trial_t trial = {0};
        loom462_startup_t check = LOOM462_PENDING;
        armed(&trial);
        loom462_reject(&check);
        completed(&trial);
        assert(!loom462_sample(&check, &trial, owner, 125));
        assert(check == LOOM462_FAILED);
        puts("PASS Lua callback error cannot be healed by later polling");
    }
    return 0;
}
