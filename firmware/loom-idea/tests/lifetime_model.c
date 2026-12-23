#include "lifetime_model.h"
#include <assert.h>
#include <limits.h>
#include <stddef.h>

#define CLOSED_BIT (1u << 31)
_Static_assert(UINT_MAX >= 0xffffffffu, "32-bit unsigned required");

lm_result lm_init(lm_lifetime *l, void *resource, void *context, const lm_ops *ops)
{
    if (!l || !resource || !context || !ops || !ops->quiesce ||
        !ops->detach_fence || !ops->restore || !ops->destroy) return LM_INVALID;
    atomic_init(&l->gate, 0u);
    if (!atomic_is_lock_free(&l->gate)) return LM_UNSUPPORTED;
    l->resource = resource;
    l->context = context;
    l->ops = *ops;
    l->state = LM_OPEN;
    l->next_step = LM_QUIESCE;
    l->operation_error = l->cleanup_error = 0;
    return LM_OK;
}

lm_result lm_visit(lm_lifetime *l, lm_visitor fn, void *argument, int *out)
{
    if (!l || !fn || !out) return LM_INVALID;
    unsigned old = atomic_load_explicit(&l->gate, memory_order_seq_cst);
    for (;;) {
        if (old & CLOSED_BIT) return LM_CLOSED;
        if (old >= LM_CAPACITY) return LM_BUSY;
        if (atomic_compare_exchange_strong_explicit(&l->gate, &old, old + 1u,
                memory_order_seq_cst, memory_order_seq_cst)) break;
    }
    /* Only admitted calls touch the immutable resource pointer. The visitor
     * may not retain it, escape this scope or call owner lifecycle operations. */
    int result = fn(l->resource, argument);
    unsigned prior = atomic_fetch_sub_explicit(&l->gate, 1u, memory_order_seq_cst);
    assert((prior & ~CLOSED_BIT) > 0u);
    *out = result;
    return LM_OK;
}

lm_result lm_begin_close(lm_lifetime *l, int operation_error)
{
    if (!l) return LM_INVALID;
    if (l->state != LM_OPEN) return LM_CLOSED;
    /* Linearization: a successful admission is either before this RMW and
     * counted, or after it and rejected. Closing never clears the count. */
    atomic_fetch_or_explicit(&l->gate, CLOSED_BIT, memory_order_seq_cst);
    l->operation_error = operation_error;
    l->state = LM_DRAINING;
    return LM_OK;
}

unsigned lm_pending(const lm_lifetime *l)
{
    assert(l);
    return atomic_load_explicit(&l->gate, memory_order_seq_cst) & ~CLOSED_BIT;
}

lm_result lm_advance(lm_lifetime *l)
{
    if (!l) return LM_INVALID;
    if (l->state == LM_OPEN) return LM_INVALID;
    if (l->state == LM_DONE) return LM_CLOSED;
    if (l->state == LM_QUARANTINED) return LM_FAILED;
    if (lm_pending(l)) return LM_BUSY;
    assert(l->state == LM_DRAINING && l->next_step < LM_FINISHED);
    lm_action actions[] = { l->ops.quiesce, l->ops.detach_fence,
                            l->ops.restore, l->ops.destroy };
    int error = actions[l->next_step](l->context);
    if (error) {
        l->cleanup_error = error;
        l->state = LM_QUARANTINED;
        return LM_FAILED;
    }
    l->next_step = (lm_step)(l->next_step + 1);
    if (l->next_step == LM_FINISHED) l->state = LM_DONE;
    return LM_OK;
}
