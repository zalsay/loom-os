#include "health_gate.h"

#include <assert.h>
#include <stddef.h>
#include <stdio.h>

static const loom_launcher_epoch_t current = {77, 13, 5};
static const loom_launcher_epoch_t stale[] = {{76, 13, 5}, {77, 12, 5}, {77, 13, 4}};
static const loom_launcher_proof_t proofs[] = {
    LOOM_PROOF_LAUNCHER_TRANSFER, LOOM_PROOF_LUA_RUNNING, LOOM_PROOF_TOUCH_DISPATCH,
};
static unsigned passed;

typedef struct {
    loom_health_gate_t gate;
    unsigned writes;
    bool platform_ok;
} trial_t;

static bool commit(void *ctx)
{
    trial_t *t = ctx;
    ++t->writes;
    return t->platform_ok;
}

static bool commit_with_reentrant_accept(void *ctx)
{
    trial_t *t = ctx;
    assert(loom_health_accept(&t->gate, current, 105, commit, t) == LOOM_HEALTH_CLOSED);
    assert(t->writes == 0);
    return commit(t);
}

static trial_t trial(void)
{
    trial_t t = { .platform_ok = true };
    assert(loom_health_begin(&t.gate, current, 100, 110) == LOOM_HEALTH_OK);
    return t;
}

static void record_all(trial_t *t)
{
    for (unsigned i = 0; i < 3; ++i)
        assert(loom_health_record(&t->gate, current, 101 + i, proofs[i], true) == LOOM_HEALTH_OK);
    assert(t->writes == 0);
}

static loom_health_result_t accept(trial_t *t, uint64_t now)
{
    return loom_health_accept(&t->gate, current, now, commit, t);
}

static void pass(const char *label)
{
    printf("PASS %02u %s\n", ++passed, label);
}

int main(void)
{
    trial_t t = {0};
    assert(accept(&t, 100) == LOOM_HEALTH_WAIT && t.writes == 0);
    pass("accept before trial stalls");
    assert(loom_health_begin(&t.gate, (loom_launcher_epoch_t){0, 13, 5}, 100, 110) == LOOM_HEALTH_INVALID);
    assert(loom_health_begin(&t.gate, (loom_launcher_epoch_t){77, 0, 5}, 100, 110) == LOOM_HEALTH_INVALID);
    assert(loom_health_begin(&t.gate, (loom_launcher_epoch_t){77, 13, 0}, 100, 110) == LOOM_HEALTH_INVALID);
    assert(loom_health_begin(&t.gate, current, 100, 100) == LOOM_HEALTH_INVALID);
    pass("no empty identity or invalid deadline");

    t = trial();
    assert(accept(&t, 100) == LOOM_HEALTH_WAIT && t.writes == 0);
    pass("armed but no receipts");
    for (unsigned missing = 0; missing < 3; ++missing) {
        t = trial();
        for (unsigned i = 0; i < 3; ++i) {
            if (i != missing)
                assert(loom_health_record(&t.gate, current, 104, proofs[i], true) == LOOM_HEALTH_OK);
        }
        assert(accept(&t, 109) == LOOM_HEALTH_WAIT && t.writes == 0);
        assert(accept(&t, 110) == LOOM_HEALTH_CLOSED && t.writes == 0);
        assert(loom_health_record(&t.gate, current, 111, proofs[missing], true) == LOOM_HEALTH_CLOSED);
        pass((const char *[]){"missing panel transfer times out", "missing running Lua times out",
                              "missing touch dispatch times out"}[missing]);
    }
    for (unsigned blocked = 0; blocked < 3; ++blocked) {
        t = trial();
        record_all(&t); /* A later fault invalidates previous positive evidence. */
        assert(loom_health_record(&t.gate, current, 104, proofs[blocked], false) == LOOM_HEALTH_CLOSED);
        assert(accept(&t, 105) == LOOM_HEALTH_CLOSED && t.writes == 0);
        assert(loom_health_begin(&t.gate, stale[1], 105, 130) == LOOM_HEALTH_CLOSED);
        pass((const char *[]){"display fault denies and cannot rearm", "Lua fault denies and cannot rearm",
                              "touch fault denies and cannot rearm"}[blocked]);
    }
    for (unsigned i = 0; i < 3; ++i) {
        t = trial();
        assert(loom_health_record(&t.gate, stale[i], 102, LOOM_PROOF_LUA_RUNNING, true) == LOOM_HEALTH_MISMATCH);
        assert(loom_health_record(&t.gate, stale[i], 102, LOOM_PROOF_LUA_RUNNING, false) == LOOM_HEALTH_MISMATCH);
        assert(loom_health_invalidate(&t.gate, stale[i]) == LOOM_HEALTH_MISMATCH);
        assert(accept(&t, 102) == LOOM_HEALTH_WAIT && t.writes == 0);
        for (unsigned j = 0; j < 3; ++j)
            assert(loom_health_record(&t.gate, current, 103, proofs[j], true) == LOOM_HEALTH_OK);
        assert(loom_health_accept(&t.gate, stale[i], 104, commit, &t) == LOOM_HEALTH_MISMATCH);
        assert(accept(&t, 105) == LOOM_HEALTH_OK && t.writes == 1);
        pass((const char *[]){"stale boot cannot contribute or accept", "wrong job cannot contribute or accept",
                              "stale lease cannot contribute or accept"}[i]);
    }

    t = trial();
    assert(loom_health_record(&t.gate, current, 101, (loom_launcher_proof_t)7, true) == LOOM_HEALTH_INVALID);
    for (unsigned i = 0; i < 3; ++i)
        assert(loom_health_record(&t.gate, current, 102+i, proofs[0], true) == LOOM_HEALTH_OK);
    assert(accept(&t, 105) == LOOM_HEALTH_WAIT && t.writes == 0);
    pass("forged combined proof and repeated transfer do not fill missing proofs");

    t = trial();
    record_all(&t);
    assert(accept(&t, 110) == LOOM_HEALTH_CLOSED && t.writes == 0);
    assert(accept(&t, 109) == LOOM_HEALTH_CLOSED && t.writes == 0);
    pass("all proofs cannot authorize exactly at or after deadline");

    t = trial();
    record_all(&t);
    assert(accept(&t, 102) == LOOM_HEALTH_CLOSED && t.writes == 0);
    pass("clock going backwards closes the trial");

    t = trial();
    record_all(&t);
    assert(loom_health_invalidate(&t.gate, current) == LOOM_HEALTH_OK);
    assert(accept(&t, 105) == LOOM_HEALTH_CLOSED && t.writes == 0);
    pass("exit or lease loss invalidates complete evidence");

    t = trial();
    record_all(&t);
    assert(loom_health_accept(&t.gate, current, 104, NULL, NULL) == LOOM_HEALTH_INVALID && t.writes == 0);
    pass("publishing evidence never commits; missing commit callback rejected");
    assert(accept(&t, 109) == LOOM_HEALTH_OK && t.writes == 1);
    pass("explicit acceptance of all current evidence commits once");
    assert(accept(&t, 150) == LOOM_HEALTH_OK && t.writes == 1);
    assert(loom_health_accept(&t.gate, stale[0], 150, commit, &t) == LOOM_HEALTH_MISMATCH);
    pass("same-epoch duplicate is idempotent; other boot gets no ACK");

    t = trial();
    record_all(&t);
    t.platform_ok = false;
    assert(accept(&t, 104) == LOOM_HEALTH_COMMIT_FAILED && t.writes == 1);
    t.platform_ok = true;
    assert(accept(&t, 105) == LOOM_HEALTH_COMMIT_FAILED && t.writes == 1);
    pass("commit failure is terminal, including uncertain partial commit");

    t = trial();
    record_all(&t);
    assert(loom_health_accept(&t.gate, current, 105, commit_with_reentrant_accept, &t) == LOOM_HEALTH_OK);
    assert(t.writes == 1);
    pass("nested accept cannot invoke commit a second time");

    t = trial();
    assert(loom_health_begin(&t.gate, stale[1], 101, 120) == LOOM_HEALTH_CLOSED);
    assert(loom_health_record(NULL, current, 101, proofs[0], true) == LOOM_HEALTH_INVALID);
    assert(loom_health_accept(NULL, current, 101, commit, &t) == LOOM_HEALTH_INVALID && t.writes == 0);
    pass("cannot silently change epoch or accept without state");
    printf("413 HOST CONTRACT PASS: %u scenarios; INSTALL HOLD\n", passed);
}
