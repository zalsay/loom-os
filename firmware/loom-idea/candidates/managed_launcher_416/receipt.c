#include "receipt.h"
#include <stddef.h>

static bool same(loom416_owner_t a, loom416_owner_t b)
{
    return a.session == b.session && a.display == b.display &&
           a.root == b.root && a.generation == b.generation;
}

uint64_t loom416_arm(loom416_ledger_t *l, loom416_owner_t owner)
{
    if (!owner.session || !owner.display || !owner.root || !owner.generation ||
            (l->phase != LOOM416_IDLE && l->phase != LOOM416_TERMINAL) ||
            l->epoch == UINT64_MAX) {
        return 0;
    }
    l->owner = owner;
    l->ticket = 0;
    l->phase = LOOM416_ARMED;
    return ++l->epoch;
}

uint64_t loom416_begin(loom416_ledger_t *l, loom416_owner_t owner)
{
    if (l->phase != LOOM416_ARMED || !same(l->owner, owner)) {
        return 0;
    }
    l->phase = LOOM416_RENDERING;
    return l->epoch;
}

uint64_t loom416_rendering(const loom416_ledger_t *l, loom416_owner_t owner)
{
    return l->phase == LOOM416_RENDERING && same(l->owner, owner) ? l->epoch : 0;
}

void loom416_cancel(loom416_ledger_t *l, uint64_t epoch)
{
    if (epoch && l->epoch == epoch) {
        l->phase = LOOM416_TERMINAL;
        l->owner = (loom416_owner_t){0};
        l->ticket = 0;
    }
}

void loom416_drop(loom416_ledger_t *l, const void *session)
{
    if (session && l->owner.session == session) {
        loom416_cancel(l, l->epoch);
    }
}

bool loom416_finish(loom416_ledger_t *l, uint64_t epoch, uint64_t ticket)
{
    if (!epoch || epoch != l->epoch || l->phase != LOOM416_RENDERING) {
        return false;
    }
    if (!ticket) {
        loom416_cancel(l, epoch);
        return false;
    }
    l->phase = LOOM416_COMPLETE;
    l->ticket = ticket;
    return true;
}

uint64_t loom416_take(loom416_ledger_t *l, loom416_owner_t owner, uint64_t epoch)
{
    if (!epoch || epoch != l->epoch || l->phase != LOOM416_COMPLETE ||
            !same(l->owner, owner)) {
        return 0;
    }
    uint64_t result = l->ticket;
    loom416_cancel(l, epoch);
    return result;
}

bool loom416_exact_transfer(uint64_t ticket, uint64_t before,
                            uint64_t submitted, uint64_t completed, bool healthy)
{
    return healthy && ticket > before && submitted == ticket && completed == ticket;
}
