#include "health_join.h"

#include <assert.h>
#include <stddef.h>
#include <stdio.h>

static int vm, session, display, root, touch, other;
static const loom429_live_t live = {{77, 13, 7}, {&vm, &session, &display, &root, &touch, 7}};
static const loom416_owner_t frame = {&session, &display, &root, 7};
static const loom_launcher_epoch_t stale[] = {{76, 13, 7}, {77, 12, 7}, {77, 13, 6}};

typedef struct {
    loom429_join_t join;
    loom416_ledger_t display;
    loom418_proof_t lua;
    unsigned attempts;
    bool succeed, reenter;
} fixture_t;

static void prepare(fixture_t *f)
{
    *f = (fixture_t){.succeed = true};
    assert(loom418_expect(&f->lua));
    assert(loom418_load(&f->lua, &vm, true, true));
    assert(loom418_bind(&f->lua, live.owner));
    assert(loom416_arm(&f->display, frame));
}

static void arm(fixture_t *f)
{
    prepare(f);
    assert(loom429_begin(&f->join, live, &f->display, &f->lua, 100, 110) == LOOM_HEALTH_OK);
}

static void complete_frame(fixture_t *f)
{
    const uint64_t epoch = loom416_begin(&f->display, frame);
    assert(epoch && loom416_rendering(&f->display, frame) == epoch);
    assert(loom416_exact_transfer(4, 3, 4, 4, true));
    assert(loom416_finish(&f->display, epoch, 4));
}

static uint32_t click(fixture_t *f)
{
    const uint32_t result = loom418_enqueue(&f->lua, live.owner, &touch, true, true);
    assert(result);
    return result;
}

static void complete_touch(fixture_t *f)
{
    const uint32_t t = click(f);
    assert(loom418_dispatch(&f->lua, t, live.owner, true));
}

static void ready(fixture_t *f)
{
    arm(f);
    complete_frame(f);
    complete_touch(f);
    assert(f->attempts == 0);
}

static bool commit(void *ctx)
{
    fixture_t *f = ctx;
    assert(f->display.phase == LOOM416_TERMINAL && !f->display.ticket);
    if (f->reenter) {
        assert(!f->attempts);
        assert(loom429_confirm(&f->join, live.epoch, live, 105, commit, f) == LOOM_HEALTH_CLOSED);
    }
    ++f->attempts;
    return f->succeed;
}

static loom_health_result_t confirm(fixture_t *f, uint64_t ms)
{
    return loom429_confirm(&f->join, live.epoch, live, ms, commit, f);
}

static void passed(const char *label)
{
    static unsigned count;
    printf("PASS %02u %s\n", ++count, label);
}

int main(void)
{
    fixture_t f = {0};
    assert(confirm(&f, 100) == LOOM_HEALTH_WAIT && !f.attempts);
    passed("unbound confirm cannot write");

    prepare(&f);
    loom429_live_t invalid = live;
    invalid.epoch.lease++;
    assert(loom429_begin(&f.join, invalid, &f.display, &f.lua, 100, 110) == LOOM_HEALTH_INVALID);
    assert(loom429_begin(&f.join, live, &f.display, &f.lua, 100, 100) == LOOM_HEALTH_INVALID);
    assert(loom429_begin(&f.join, live, NULL, &f.lua, 100, 110) == LOOM_HEALTH_INVALID);
    assert(!f.attempts && !f.join.bound.epoch.boot);
    passed("invalid lease relation, source or deadline rejected");

    prepare(&f);
    const loom418_proof_t empty = {0};
    assert(loom429_begin(&f.join, live, &f.display, &empty, 100, 110) == LOOM_HEALTH_WAIT);
    assert(confirm(&f, 101) == LOOM_HEALTH_WAIT && !f.attempts);
    passed("no running Lua state cannot bind");

    prepare(&f);
    loom416_drop(&f.display, &session);
    assert(loom429_begin(&f.join, live, &f.display, &f.lua, 100, 110) == LOOM_HEALTH_WAIT);
    prepare(&f);
    complete_frame(&f);
    assert(loom429_begin(&f.join, live, &f.display, &f.lua, 100, 110) == LOOM_HEALTH_WAIT);
    prepare(&f);
    complete_touch(&f);
    assert(loom429_begin(&f.join, live, &f.display, &f.lua, 100, 110) == LOOM_HEALTH_WAIT);
    passed("cannot bind a lost frame or pre-existing display or touch receipt");

    arm(&f);
    assert(loom429_begin(&f.join, live, &f.display, &f.lua, 100, 110) == LOOM_HEALTH_CLOSED);
    assert(confirm(&f, 101) == LOOM_HEALTH_WAIT && !f.attempts);
    passed("only one binding; Lua alone cannot write");

    arm(&f);
    complete_touch(&f);
    assert(confirm(&f, 103) == LOOM_HEALTH_WAIT && !f.attempts);
    assert(loom416_begin(&f.display, frame));
    assert(confirm(&f, 104) == LOOM_HEALTH_WAIT && !f.attempts);
    passed("touch alone or an in-flight frame does not confirm");

    arm(&f);
    complete_frame(&f);
    const uint32_t ticket = click(&f);
    assert(confirm(&f, 102) == LOOM_HEALTH_WAIT);
    assert(!loom418_dispatch(&f.lua, ticket, live.owner, false));
    assert(confirm(&f, 103) == LOOM_HEALTH_WAIT && !f.attempts);
    assert(f.display.phase == LOOM416_COMPLETE);
    passed("enqueued or failed callback is not a touch receipt");

    arm(&f);
    const uint64_t epoch = loom416_begin(&f.display, frame);
    assert(epoch && !loom416_exact_transfer(4, 3, 4, 3, true));
    assert(!loom416_finish(&f.display, epoch, 0));
    complete_touch(&f);
    assert(confirm(&f, 105) == LOOM_HEALTH_CLOSED && !f.attempts);
    passed("inexact transfer cancels the trial");

    ready(&f);
    for (unsigned i = 0; i < sizeof stale / sizeof *stale; ++i)
        assert(loom429_confirm(&f.join, stale[i], live, 105, commit, &f) == LOOM_HEALTH_MISMATCH);
    assert(f.attempts == 0 && f.display.phase == LOOM416_COMPLETE);
    passed("stale boot, wrong job and wrong lease requests cannot commit or consume");

    for (unsigned i = 0; i < sizeof stale / sizeof *stale; ++i) {
        ready(&f);
        loom429_live_t changed = live;
        changed.epoch = stale[i];
        assert(loom429_confirm(&f.join, live.epoch, changed, 105, commit, &f) == LOOM_HEALTH_CLOSED);
        assert(confirm(&f, 106) == LOOM_HEALTH_CLOSED && !f.attempts);
    }
    passed("native epoch change closes even for a once-correct request");

    for (unsigned i = 0; i < 6; ++i) {
        ready(&f);
        loom429_live_t changed = live;
        switch (i) {
        case 0: changed.owner.vm = &other; break;
        case 1: changed.owner.session = &other; break;
        case 2: changed.owner.display = &other; break;
        case 3: changed.owner.root = &other; break;
        case 4: changed.owner.touch = &other; break;
        case 5: changed.owner.generation++; break;
        }
        assert(loom429_confirm(&f.join, live.epoch, changed, 105, commit, &f) == LOOM_HEALTH_CLOSED);
        assert(!f.attempts);
    }
    passed("all six native owner fields rechecked");

    ready(&f);
    loom418_end(&f.lua, &vm, NULL, false);
    assert(confirm(&f, 105) == LOOM_HEALTH_CLOSED && !f.attempts);
    ready(&f);
    loom416_drop(&f.display, &session);
    assert(confirm(&f, 105) == LOOM_HEALTH_CLOSED && !f.attempts);
    passed("Lua exit or display lease drop revokes completed evidence");

    ready(&f);
    loom416_drop(&f.display, &session);
    assert(loom416_arm(&f.display, frame));
    complete_frame(&f);
    assert(confirm(&f, 105) == LOOM_HEALTH_CLOSED && !f.attempts);
    passed("a new frame epoch cannot replace the bound receipt");

    ready(&f);
    assert(loom416_take(&f.display, frame, f.display.epoch) == 4);
    assert(confirm(&f, 105) == LOOM_HEALTH_CLOSED && !f.attempts);
    passed("already consumed display receipt cannot be joined");

    prepare(&f);
    loom429_invalidate(&f.join);
    assert(loom429_begin(&f.join, live, &f.display, &f.lua, 100, 110) == LOOM_HEALTH_CLOSED);
    ready(&f);
    loom429_invalidate(&f.join);
    assert(confirm(&f, 105) == LOOM_HEALTH_CLOSED && !f.attempts);
    passed("native revocation is terminal even before binding");

    ready(&f);
    assert(confirm(&f, 110) == LOOM_HEALTH_CLOSED && !f.attempts);
    assert(confirm(&f, 109) == LOOM_HEALTH_CLOSED && !f.attempts);
    passed("exact deadline denies even with three receipts");

    arm(&f);
    assert(confirm(&f, 105) == LOOM_HEALTH_WAIT);
    complete_frame(&f);
    complete_touch(&f);
    assert(confirm(&f, 104) == LOOM_HEALTH_CLOSED && !f.attempts);
    passed("clock cannot move backwards after an incomplete attempt");

    ready(&f);
    assert(loom429_confirm(&f.join, live.epoch, live, 105, NULL, NULL) == LOOM_HEALTH_INVALID);
    assert(!f.attempts && f.display.phase == LOOM416_COMPLETE);
    assert(confirm(&f, 106) == LOOM_HEALTH_OK && f.attempts == 1);
    passed("no commit callback leaves the receipt intact");

    ready(&f);
    f.reenter = true;
    assert(confirm(&f, 105) == LOOM_HEALTH_OK && f.attempts == 1);
    assert(confirm(&f, 150) == LOOM_HEALTH_OK && f.attempts == 1);
    loom429_invalidate(&f.join);
    assert(confirm(&f, 151) == LOOM_HEALTH_CLOSED && f.attempts == 1);
    passed("explicit complete receipt commits once; nested, duplicate and revoked confirm do not write");

    ready(&f);
    f.succeed = false;
    assert(confirm(&f, 105) == LOOM_HEALTH_COMMIT_FAILED && f.attempts == 1);
    f.succeed = true;
    assert(confirm(&f, 106) == LOOM_HEALTH_COMMIT_FAILED && f.attempts == 1);
    passed("failed or uncertain commit cannot retry");
    return 0;
}
