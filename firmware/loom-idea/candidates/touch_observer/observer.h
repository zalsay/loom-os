#ifndef LOOM_TOUCH_OBSERVER_CANDIDATE_H
#define LOOM_TOUCH_OBSERVER_CANDIDATE_H

#include <stddef.h>
#include <stdint.h>

#define LOOM_OBSERVER_CAPACITY 8

typedef void (*lo_callback)(void *context, const void *event);
typedef void (*lo_mutex_fn)(void *context);

typedef enum {
    LO_OK = 0, LO_INVALID, LO_BUSY, LO_STALE, LO_PENDING, LO_BLOCKED,
    LO_FULL, LO_EXHAUSTED
} lo_status;

typedef enum { LO_EMPTY = 0, LO_OPEN, LO_DRAINING, LO_QUARANTINED } lo_phase;
typedef enum { LO_FREE = 0, LO_RESERVED, LO_RUNNING } lo_slot_phase;

typedef struct {
    uint64_t serial;
    lo_slot_phase phase;
} lo_slot;

typedef struct lo_observer {
    /* Caller owns stable storage; private after initialization. */
    lo_mutex_fn lock, unlock;
    void *mutex_context;
    lo_callback callback;
    void *callback_context;
    lo_phase phase;
    uint64_t generation, last_serial;
    int first_error;
    lo_slot slots[LOOM_OBSERVER_CAPACITY];
} lo_observer;

typedef struct {
    const lo_observer *owner;
    uint64_t generation, serial;
    size_t slot;
} lo_ticket;

typedef struct {
    lo_phase phase;
    uint64_t generation;
    size_t reserved, running;
    int first_error;
} lo_state;

/* Infallible mutex with acquire/release semantics; never call this from ISR.
 * Initialize exactly once before sharing, with zero-initialized storage. */
lo_status lo_init(lo_observer *o, lo_mutex_fn lock, lo_mutex_fn unlock, void *mutex);
lo_status lo_install(lo_observer *o, lo_callback callback, void *context, uint64_t *generation);
/* The producer supplies its original generation; never late-bind old work. */
lo_status lo_reserve(lo_observer *o, uint64_t generation, lo_ticket *ticket);
lo_status lo_invoke(lo_observer *o, lo_ticket ticket, const void *event);
lo_status lo_cancel(lo_observer *o, lo_ticket ticket);
/* Only lifecycle owner may detach, reap or quarantine. No drain call waits. */
lo_status lo_detach(lo_observer *o, uint64_t generation);
lo_status lo_reap(lo_observer *o, uint64_t generation);
lo_status lo_quarantine(lo_observer *o, uint64_t generation, int error);
lo_status lo_read(lo_observer *o, lo_state *out);

#endif
