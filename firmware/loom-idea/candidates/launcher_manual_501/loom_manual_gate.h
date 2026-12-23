#pragma once
#include <stdbool.h>
#include <stdatomic.h>

enum { MANUAL_CLOSED, MANUAL_READY, MANUAL_QUEUED, MANUAL_CONSUMED };

static inline bool loom_manual_move(atomic_uint *state, unsigned from, unsigned to)
{
    return atomic_compare_exchange_strong(state, &from, to);
}
