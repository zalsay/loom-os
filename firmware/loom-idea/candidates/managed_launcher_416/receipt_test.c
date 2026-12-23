#include "receipt.h"
#include <assert.h>
#include <stdio.h>

static int session, other_session, display, other_display, root, other_root;
static const loom416_owner_t owner = {&session, &display, &root, 3};

#define CASE(label, ...) do { __VA_ARGS__; puts("PASS " label); } while (0)

int main(void)
{
    CASE("exact fresh TE completion", assert(loom416_exact_transfer(9, 8, 9, 9, true)));
    CASE("submission without DMA", assert(!loom416_exact_transfer(9, 8, 9, 8, true)));
    CASE("already completed before commit", assert(!loom416_exact_transfer(9, 9, 9, 9, true)));
    CASE("different submitted ticket", assert(!loom416_exact_transfer(9, 8, 10, 9, true)));
    CASE("later completion watermark", assert(!loom416_exact_transfer(9, 8, 9, 10, true)));
    CASE("faulted tracker", assert(!loom416_exact_transfer(9, 8, 9, 9, false)));
    CASE("zero sentinel", assert(!loom416_exact_transfer(0, 0, 0, 0, true)));
    CASE("invalid leases", 
         loom416_ledger_t l = {0};
         assert(!loom416_arm(&l, (loom416_owner_t){&session, &display, &root, 0}));
         assert(!loom416_arm(&l, (loom416_owner_t){&session, &display, NULL, 3})));
    CASE("cannot complete at marker", 
         loom416_ledger_t l = {0}; uint64_t e = loom416_arm(&l, owner);
         assert(e && !loom416_finish(&l, e, 9) && !loom416_take(&l, owner, e)));
    CASE("baseline and wrong session", 
         loom416_ledger_t l = {0}; assert(loom416_arm(&l, owner));
         assert(!loom416_begin(&l, (loom416_owner_t){&other_session, &display, &root, 3})));
    CASE("wrong root or display", 
         loom416_ledger_t l = {0}; assert(loom416_arm(&l, owner));
         assert(!loom416_begin(&l, (loom416_owner_t){&session, &display, &other_root, 3}));
         assert(!loom416_begin(&l, (loom416_owner_t){&session, &other_display, &root, 3})));
    CASE("wrong generation", 
         loom416_ledger_t l = {0}; assert(loom416_arm(&l, owner));
         assert(!loom416_begin(&l, (loom416_owner_t){&session, &display, &root, 4})));
    CASE("one shot from actual refresh", 
         loom416_ledger_t l = {0}; uint64_t e = loom416_arm(&l, owner);
         assert(e && loom416_begin(&l, owner) == e && loom416_rendering(&l, owner) == e);
         assert(!loom416_arm(&l, owner) && !loom416_begin(&l, owner));
         assert(!loom416_take(&l, owner, e) && loom416_finish(&l, e, 9));
         assert(!loom416_finish(&l, e, 11) && !loom416_rendering(&l, owner));
         assert(loom416_take(&l, owner, e) == 9 && !loom416_take(&l, owner, e)));
    CASE("commit error or no transfer", 
         loom416_ledger_t l = {0}; uint64_t e = loom416_arm(&l, owner);
         assert(loom416_begin(&l, owner) == e && !loom416_finish(&l, e, 0));
         assert(!loom416_finish(&l, e, 9) && !loom416_take(&l, owner, e)));
    CASE("timeout before refresh", 
         loom416_ledger_t l = {0}; uint64_t e = loom416_arm(&l, owner);
         loom416_cancel(&l, e);
         assert(!loom416_begin(&l, owner) && !loom416_finish(&l, e, 9)));
    CASE("exit before take", 
         loom416_ledger_t l = {0}; uint64_t e = loom416_arm(&l, owner);
         assert(loom416_begin(&l, owner) == e && loom416_finish(&l, e, 9));
         loom416_drop(&l, &session);
         assert(!loom416_take(&l, owner, e)));
    CASE("handoff during commit", 
         loom416_ledger_t l = {0}; uint64_t e = loom416_arm(&l, owner);
         assert(loom416_begin(&l, owner) == e);
         loom416_drop(&l, &session);
         assert(!loom416_finish(&l, e, 9) && !loom416_take(&l, owner, e)));
    CASE("unrelated session cannot revoke", 
         loom416_ledger_t l = {0}; uint64_t e = loom416_arm(&l, owner);
         assert(loom416_begin(&l, owner) == e);
         loom416_drop(&l, &other_session);
         assert(loom416_finish(&l, e, 9) && loom416_take(&l, owner, e) == 9));
    CASE("read requires same root and lease", 
         loom416_ledger_t l = {0}; uint64_t e = loom416_arm(&l, owner);
         assert(loom416_begin(&l, owner) == e && loom416_finish(&l, e, 9));
         assert(!loom416_take(&l, (loom416_owner_t){&session, &display, &other_root, 3}, e));
         assert(!loom416_take(&l, (loom416_owner_t){&session, &display, &root, 4}, e)));
    CASE("reused pointers do not reuse epoch", 
         loom416_ledger_t l = {0}; uint64_t old = loom416_arm(&l, owner);
         assert(loom416_begin(&l, owner) == old);
         loom416_drop(&l, &session);
         uint64_t current = loom416_arm(&l, owner);
         assert(current > old && loom416_begin(&l, owner) == current);
         loom416_cancel(&l, old);
         assert(!loom416_finish(&l, old, 9));
         assert(loom416_finish(&l, current, 10) && !loom416_take(&l, owner, old));
         assert(loom416_take(&l, owner, current) == 10));
    CASE("epoch wrap fails closed", 
         loom416_ledger_t l = {.epoch = UINT64_MAX, .phase = LOOM416_TERMINAL};
         assert(!loom416_arm(&l, owner)));
    return 0;
}
