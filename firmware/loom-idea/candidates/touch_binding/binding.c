#include "binding.h"

static bool same_key(lh_key a, lh_key b)
{
    return a.owner==b.owner && a.generation==b.generation && a.request==b.request;
}

static tb_status match(const tb_binding *b, lh_key key)
{
    if (!b || !key.owner || !key.generation || !key.request) return TB_INVALID;
    if (b->phase == TB_EMPTY || !same_key(b->key, key)) return TB_STALE;
    return b->phase == TB_QUARANTINED ? TB_ISOLATED : TB_OK;
}

tb_status tb_init(tb_binding *b, lo_mutex_fn lock, lo_mutex_fn unlock, void *mutex,
                  tb_now_fn now, void *clock)
{
    if (!b || !now) return TB_INVALID;
    const lo_status r = lo_init(&b->observer, lock, unlock, mutex);
    if (r == LO_OK) {
        b->now = now;
        b->clock = clock;
    }
    return r == LO_OK ? TB_OK : r == LO_BUSY ? TB_BUSY : TB_INVALID;
}

tb_status tb_bind(tb_binding *b, lh_handoff *h, lh_key key, lo_callback callback,
                  void *context, tb_source *source)
{
    lh_view view;
    if (!b || !b->now || !h || !callback || !context || !source) return TB_INVALID;
    if (b->phase == TB_QUARANTINED) return TB_ISOLATED;
    if (b->phase != TB_EMPTY) return TB_BUSY;
    if (lh_read(h, key, &view) != LH_OK) return TB_STALE;
    if (view.phase != LH_RUNNING) return TB_BUSY;
    uint64_t generation;
    if (lo_install(&b->observer, callback, context, &generation) != LO_OK) return TB_INVARIANT;
    b->handoff = h;
    b->key = key;
    b->retained = context;
    b->generation = generation;
    b->phase = TB_ACTIVE;
    *source = (tb_source){ &b->observer, generation };
    return TB_OK;
}

lo_status tb_publish(tb_source src, const tb_snapshot *snapshot, tb_enqueue_fn enqueue, void *queue)
{
    if (!snapshot || snapshot->count > TB_POINTS || !enqueue) return LO_INVALID;
    tb_item item = {.snapshot.count=snapshot->count};
    for (size_t i = 0; i < snapshot->count; ++i) item.snapshot.points[i] = snapshot->points[i];
    const lo_status r = lo_reserve(src.registry, src.generation, &item.ticket);
    if (r != LO_OK) return r;
    if (enqueue(queue, item)) return LO_OK;
    const lo_status canceled = lo_cancel(src.registry, item.ticket);
    return canceled == LO_OK ? LO_FULL : canceled;
}

lo_status tb_deliver(lo_observer *registry, const tb_item *item)
{
    if (!item || item->snapshot.count > TB_POINTS) return LO_INVALID;
    return lo_invoke(registry, item->ticket, &item->snapshot);
}

lo_status tb_drop(lo_observer *registry, const tb_item *item)
{
    return !item ? LO_INVALID : lo_cancel(registry, item->ticket);
}

static tb_status isolate(tb_binding *b, int error, bool registry_already_drained)
{
    /* A reap that raced the deadline may already have closed the registry;
     * the dispatcher still owns the context and permanently blocks rebind. */
    const lo_status r = registry_already_drained ? LO_OK :
        lo_quarantine(&b->observer, b->generation, error);
    b->first_error = error;
    b->phase = TB_QUARANTINED;
    /* Report only an error; never upgrade an observer receipt to full drain. */
    const lh_result notified = lh_note_drain(b->handoff, b->key, 0, error);
    lh_view view;
    if (r != LO_OK || notified != LH_BLOCKED || lh_read(b->handoff, b->key, &view) != LH_OK ||
            view.phase != LH_QUARANTINED || view.handoff_error != error ||
            view.failure_stage != LH_FAILED_DRAIN) return TB_INVARIANT;
    return TB_ISOLATED;
}

tb_status tb_begin(tb_binding *b, lh_key key, uint64_t deadline)
{
    const tb_status status = match(b, key);
    if (status != TB_OK) return status;
    if (b->phase != TB_ACTIVE) return TB_BUSY;
    lh_view view;
    if (lh_read(b->handoff, key, &view) != LH_OK || view.phase != LH_WAIT_DRAIN) return TB_BUSY;
    b->last_now = b->now(b->clock);
    if (lo_detach(&b->observer, b->generation) != LO_OK) return TB_INVARIANT;
    b->deadline = deadline;
    b->phase = TB_DRAINING;
    const uint64_t now = b->now(b->clock);
    if (now < b->last_now) return isolate(b, TB_ERR_CLOCK, false);
    if (now >= deadline) return isolate(b, TB_ERR_DEADLINE, false);
    b->last_now = now;
    return TB_OK;
}

tb_status tb_poll(tb_binding *b, lh_key key)
{
    const tb_status status = match(b, key);
    if (status != TB_OK) return status;
    if (b->phase != TB_DRAINING) return TB_BUSY;
    const uint64_t before = b->now(b->clock);
    if (before < b->last_now) return isolate(b, TB_ERR_CLOCK, false);
    if (before >= b->deadline) return isolate(b, TB_ERR_DEADLINE, false);
    const lo_status r = lo_reap(&b->observer, b->generation);
    const uint64_t after = b->now(b->clock);
    if (after < before) return isolate(b, TB_ERR_CLOCK, r == LO_OK);
    if (after >= b->deadline) return isolate(b, TB_ERR_DEADLINE, r == LO_OK);
    b->last_now = after;
    if (r == LO_PENDING) return TB_PENDING;
    if (r != LO_OK) return TB_INVARIANT;
    b->phase = TB_OBSERVER_DONE;
    return TB_OK;
}

tb_status tb_take_observer_context(tb_binding *b, lh_key key, void **context)
{
    if (!context) return TB_INVALID;
    const tb_status status = match(b, key);
    if (status != TB_OK) return status;
    if (b->phase != TB_OBSERVER_DONE) return TB_PENDING;
    *context = b->retained;
    b->retained = NULL;
    b->handoff = NULL;
    b->phase = TB_EMPTY;
    return TB_OK;
}
