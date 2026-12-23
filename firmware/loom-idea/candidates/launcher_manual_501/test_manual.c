#include <assert.h>
#include "loom_manual_gate.h"

int main(void)
{
    atomic_uint state = MANUAL_CLOSED;
    assert(!loom_manual_move(&state, MANUAL_READY, MANUAL_QUEUED));
    assert(!loom_manual_move(&state, MANUAL_QUEUED, MANUAL_CONSUMED));
    assert(loom_manual_move(&state, MANUAL_CLOSED, MANUAL_READY));
    assert(!loom_manual_move(&state, MANUAL_QUEUED, MANUAL_CONSUMED));
    assert(loom_manual_move(&state, MANUAL_READY, MANUAL_QUEUED));
    assert(!loom_manual_move(&state, MANUAL_READY, MANUAL_QUEUED));
    assert(loom_manual_move(&state, MANUAL_QUEUED, MANUAL_CONSUMED));
    assert(!loom_manual_move(&state, MANUAL_CLOSED, MANUAL_READY));
    assert(!loom_manual_move(&state, MANUAL_READY, MANUAL_QUEUED));
    assert(!loom_manual_move(&state, MANUAL_QUEUED, MANUAL_CONSUMED));
    return 0;
}
