#include "observer.h"

static int ready(const lo_observer *o)
{
    return o && o->lock && o->unlock;
}

lo_status lo_init(lo_observer *o, lo_mutex_fn lock, lo_mutex_fn unlock, void *mutex)
{
    if (!o || !lock || !unlock) return LO_INVALID;
    if (o->lock || o->unlock) return LO_BUSY;
    *o = (lo_observer){.lock=lock, .unlock=unlock, .mutex_context=mutex};
    return LO_OK;
}

lo_status lo_install(lo_observer *o, lo_callback callback, void *context, uint64_t *generation)
{
    if (!ready(o) || !callback || !generation) return LO_INVALID;
    o->lock(o->mutex_context);
    lo_status ret = LO_OK;
    if (o->phase == LO_QUARANTINED) ret = LO_BLOCKED;
    else if (o->phase != LO_EMPTY) ret = LO_BUSY;
    else if (o->generation == UINT64_MAX) ret = LO_EXHAUSTED;
    else {
        ++o->generation;
        o->callback = callback;
        o->callback_context = context;
        o->phase = LO_OPEN;
        *generation = o->generation;
    }
    o->unlock(o->mutex_context);
    return ret;
}

lo_status lo_reserve(lo_observer *o, uint64_t generation, lo_ticket *ticket)
{
    if (!ready(o) || !generation || !ticket) return LO_INVALID;
    o->lock(o->mutex_context);
    lo_status ret = LO_FULL;
    if (o->generation != generation) ret = LO_STALE;
    else if (o->phase != LO_OPEN) ret = LO_BLOCKED;
    else if (o->last_serial == UINT64_MAX) ret = LO_EXHAUSTED;
    else {
        for (size_t i = 0; i < LOOM_OBSERVER_CAPACITY; ++i) {
            if (o->slots[i].phase != LO_FREE) continue;
            const uint64_t serial = ++o->last_serial;
            o->slots[i] = (lo_slot){.serial=serial, .phase=LO_RESERVED};
            *ticket = (lo_ticket){.owner=o, .generation=o->generation, .serial=serial, .slot=i};
            ret = LO_OK;
            break;
        }
    }
    o->unlock(o->mutex_context);
    return ret;
}

/* Caller holds the mutex. Bind a ticket to object, generation and slot use. */
static lo_status ticket_status(const lo_observer *o, lo_ticket t)
{
    if (!t.owner || !t.generation || !t.serial || t.slot >= LOOM_OBSERVER_CAPACITY) return LO_INVALID;
    if (t.owner != o || t.generation != o->generation ||
            o->slots[t.slot].phase == LO_FREE || o->slots[t.slot].serial != t.serial) return LO_STALE;
    return o->slots[t.slot].phase == LO_RUNNING ? LO_BUSY : LO_OK;
}

lo_status lo_invoke(lo_observer *o, lo_ticket ticket, const void *event)
{
    if (!ready(o)) return LO_INVALID;
    o->lock(o->mutex_context);
    lo_status ret = ticket_status(o, ticket);
    if (ret == LO_OK && o->phase == LO_QUARANTINED) ret = LO_BLOCKED;
    if (ret != LO_OK) {
        o->unlock(o->mutex_context);
        return ret;
    }
    o->slots[ticket.slot].phase = LO_RUNNING;
    lo_callback cb = o->callback;
    void *ctx = o->callback_context;
    o->unlock(o->mutex_context);

    cb(ctx, event);

    /* Only this invocation can release its running slot, after the outer call. */
    o->lock(o->mutex_context);
    o->slots[ticket.slot] = (lo_slot){0};
    o->unlock(o->mutex_context);
    return LO_OK;
}

lo_status lo_cancel(lo_observer *o, lo_ticket ticket)
{
    if (!ready(o)) return LO_INVALID;
    o->lock(o->mutex_context);
    const lo_status ret = ticket_status(o, ticket);
    if (ret == LO_OK) o->slots[ticket.slot] = (lo_slot){0};
    o->unlock(o->mutex_context);
    return ret;
}

static lo_status generation_status(const lo_observer *o, uint64_t generation)
{
    if (!generation) return LO_INVALID;
    if (o->phase == LO_EMPTY || o->generation != generation) return LO_STALE;
    return o->phase == LO_QUARANTINED ? LO_BLOCKED : LO_OK;
}

lo_status lo_detach(lo_observer *o, uint64_t generation)
{
    if (!ready(o)) return LO_INVALID;
    o->lock(o->mutex_context);
    lo_status ret = generation_status(o, generation);
    if (ret == LO_OK) o->phase = LO_DRAINING;
    o->unlock(o->mutex_context);
    return ret;
}

lo_status lo_reap(lo_observer *o, uint64_t generation)
{
    if (!ready(o)) return LO_INVALID;
    o->lock(o->mutex_context);
    lo_status ret = generation_status(o, generation);
    if (ret == LO_OK && o->phase != LO_DRAINING) ret = LO_BUSY;
    for (size_t i = 0; ret == LO_OK && i < LOOM_OBSERVER_CAPACITY; ++i) {
        if (o->slots[i].phase != LO_FREE) ret = LO_PENDING;
    }
    if (ret == LO_OK) {
        o->callback = NULL;
        o->callback_context = NULL;
        o->phase = LO_EMPTY;
    }
    o->unlock(o->mutex_context);
    return ret;
}

lo_status lo_quarantine(lo_observer *o, uint64_t generation, int error)
{
    if (!ready(o) || error == 0) return LO_INVALID;
    o->lock(o->mutex_context);
    lo_status ret = generation_status(o, generation);
    if (ret == LO_OK && o->phase != LO_DRAINING) ret = LO_BUSY;
    if (ret == LO_OK) {
        o->first_error = error;
        o->phase = LO_QUARANTINED;
    }
    o->unlock(o->mutex_context);
    return ret;
}

lo_status lo_read(lo_observer *o, lo_state *out)
{
    if (!ready(o) || !out) return LO_INVALID;
    o->lock(o->mutex_context);
    lo_state snapshot = {.phase=o->phase,.generation=o->generation,.first_error=o->first_error};
    for (size_t i = 0; i < LOOM_OBSERVER_CAPACITY; ++i) {
        if (o->slots[i].phase == LO_RESERVED) ++snapshot.reserved;
        else if (o->slots[i].phase == LO_RUNNING) ++snapshot.running;
    }
    *out = snapshot;
    o->unlock(o->mutex_context);
    return LO_OK;
}
