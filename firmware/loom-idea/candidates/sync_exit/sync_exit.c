#include "sync_exit.h"

static bool valid_path(sx_path path) { return path == SX_RAW || path == SX_LVGL; }
static bool same(lh_key a, lh_key b) {
    return a.owner == b.owner && a.generation == b.generation && a.request == b.request;
}

lo_status sx_notify(sx_activation activation, const tb_snapshot *snapshot)
{
    if (!valid_path(activation.path) || !snapshot || snapshot->count > TB_POINTS) return LO_INVALID;
    tb_snapshot published = {.count=snapshot->count};
    for (size_t i = 0; i < snapshot->count; ++i) published.points[i] = snapshot->points[i];
    lo_ticket ticket;
    lo_observer *registry = activation.source.registry;
    const lo_status reserved = lo_reserve(registry, activation.source.generation, &ticket);
    if (reserved != LO_OK) return reserved;
    /* Synchronous on the caller stack. Reserve holds the same admission lock
     * as detach; invoke takes the ticket and calls outside the registry lock. */
    const lo_status result = lo_invoke(registry, ticket, &published);
    if (result == LO_BLOCKED && lo_cancel(registry, ticket) != LO_OK) return LO_INVALID;
    return result;
}

sx_status sx_bind(sx_exit *x, tb_binding *binding, lh_key key, sx_capsule live,
                  sx_ops ops, lo_callback notify, void *touch_context)
{
    if (!x || !binding || !live.vm || !live.exec || !live.job || !live.output ||
        !ops.disarm || !ops.cleanup || !ops.close || !ops.complete || !notify || !touch_context)
        return SX_INVALID;
    if (x->phase != SX_NEW) return SX_BUSY;
    if (lh_init(&x->handoff, key) != LH_OK) return SX_INVALID;
    if (tb_bind(binding, &x->handoff, key, notify, touch_context, &x->source) != TB_OK) {
        x->phase = SX_QUARANTINED;
        return SX_BLOCKED;
    }
    x->key = key;
    x->binding = binding;
    x->live = live;
    x->ops = ops;
    x->phase = SX_RUNNING;
    return SX_OK;
}

sx_status sx_source(const sx_exit *x, sx_path path, sx_activation *out)
{
    if (!x || !out || !valid_path(path)) return SX_INVALID;
    if (x->phase != SX_RUNNING || x->in_call) return SX_BUSY;
    *out = (sx_activation){x->source, path};
    return SX_OK;
}

static sx_status match(const sx_exit *x, lh_key key)
{
    if (!x || x->phase == SX_NEW || !key.owner || !key.generation || !key.request) return SX_INVALID;
    if (!same(x->key, key)) return SX_STALE;
    if (x->in_call) return SX_BUSY;
    return x->phase == SX_QUARANTINED ? SX_BLOCKED : SX_OK;
}

static sx_status quarantine(sx_exit *x, sx_status r)
{
    x->phase = SX_QUARANTINED;
    return r;
}

sx_status sx_stop(sx_exit *x, lh_key key, int execution_result, uint64_t deadline)
{
    const sx_status status = match(x, key);
    if (status != SX_OK) return status;
    if (x->phase != SX_RUNNING) return SX_BUSY;
    x->in_call = true;
    sx_status out = SX_INVARIANT;
    if (lh_note_stopped(&x->handoff, key, execution_result) == LH_OK) {
        const tb_status r = tb_begin(x->binding, key, deadline);
        if (r == TB_OK) {
            x->phase = SX_WAITING;
            x->last_now = x->binding->last_now;
            out = SX_OK;
        } else if (r == TB_ISOLATED) out = SX_BLOCKED;
    }
    if (out != SX_OK) quarantine(x, out);
    x->in_call = false;
    return out;
}

static int run_cleanup(void *ctx)
{
    sx_exit *x = ctx;
    x->ops.disarm(x->live.vm);
    return x->ops.cleanup(x->live);
}

static sx_status finish(sx_exit *x, const sx_proof *external)
{
    tb_binding *b = x->binding;
    if (b->phase != TB_OBSERVER_DONE) {
        const tb_status r = tb_poll(b, x->key);
        if (r == TB_PENDING) return SX_WAIT;
        if (r != TB_OK) return quarantine(x, r == TB_ISOLATED ? SX_BLOCKED : SX_INVARIANT);
    }
    const uint64_t now = b->now(b->clock);
    const int failure = (now < x->last_now || now < b->last_now) ? TB_ERR_CLOCK :
                        now >= b->deadline ? TB_ERR_DEADLINE : 0;
    if (failure) {
        const lh_result r = lh_note_drain(&x->handoff, x->key, 0, failure);
        return quarantine(x, r == LH_BLOCKED ? SX_BLOCKED : SX_INVARIANT);
    }
    x->last_now = now;
    if (!external || external->flags != SX_EXTERNAL_ALL) return SX_WAIT;
    if (lh_note_drain(&x->handoff, x->key, LH_FULL_DRAIN, 0) != LH_OK)
        return quarantine(x, SX_INVARIANT);
    const lh_result r = lh_run_cleanup(&x->handoff, x->key, run_cleanup, x);
    if (r != LH_OK) return quarantine(x, r == LH_BLOCKED ? SX_BLOCKED : SX_INVARIANT);
    lh_view view;
    if (lh_read(&x->handoff, x->key, &view) != LH_OK ||
        lh_take_vm_close(&x->handoff, x->key) != LH_OK) return quarantine(x, SX_INVARIANT);
    x->ops.close(x->live.vm);
    x->live.vm = NULL;
    /* Keep binding non-reusable through VM finalizers. Both states below
     * follow the externally serialized owner contract. */
    void *observer_context = NULL;
    if (tb_take_observer_context(b, x->key, &observer_context) != TB_OK)
        return quarantine(x, SX_INVARIANT);
    const sx_capsule closed = x->live;
    x->live = (sx_capsule){0};
    x->phase = SX_CLOSED;
    x->in_call = false;
    /* The final sink may release the capsule's owner: no later dereference. */
    x->ops.complete(closed, view.execution_result);
    return SX_OK;
}

sx_status sx_advance(sx_exit *x, lh_key key, const sx_proof *external)
{
    const sx_status status = match(x, key);
    if (status != SX_OK) return status;
    if (x->phase != SX_WAITING) return SX_BUSY;
    if (external && (!same(key, external->key) || external->activation != x->source.generation))
        return SX_STALE;
    if (external && (external->flags & ~(unsigned)SX_EXTERNAL_ALL)) return SX_INVALID;
    x->in_call = true;
    const sx_status r = finish(x, external);
    if (r != SX_OK) x->in_call = false;
    return r;
}
