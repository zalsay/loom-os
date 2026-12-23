#ifndef LOOM_CANDIDATE_TOUCH_BINDING_H
#define LOOM_CANDIDATE_TOUCH_BINDING_H

#include "../touch_observer/observer.h"
#include "../exit_handoff/handoff.h"

/* Host fixture shape; the SDK snapshot and configured capacity are not linked. */
#define TB_POINTS 8
typedef struct { int32_t id, x, y; } tb_point;
typedef struct { size_t count; tb_point points[TB_POINTS]; } tb_snapshot;
typedef struct { lo_observer *registry; uint64_t generation; } tb_source;
typedef struct { lo_ticket ticket; tb_snapshot snapshot; } tb_item;

/* Copy the item by value. False means no consumer can ever see that item. */
typedef bool (*tb_enqueue_fn)(void *queue, tb_item item);
typedef uint64_t (*tb_now_fn)(void *clock);

typedef enum { TB_EMPTY=0, TB_ACTIVE, TB_DRAINING, TB_OBSERVER_DONE, TB_QUARANTINED } tb_phase;
typedef enum { TB_OK=0, TB_INVALID, TB_STALE, TB_BUSY, TB_PENDING, TB_ISOLATED, TB_INVARIANT } tb_status;
enum { TB_ERR_DEADLINE=-3601, TB_ERR_CLOCK=-3602 };

/* Stable, zero-initialized once. Only the serialized lifecycle owner calls
 * lifecycle functions or reads these fields. Producers use copied tb_source. */
typedef struct {
    lo_observer observer;
    lh_handoff *handoff;
    lh_key key;
    void *retained;
    tb_now_fn now;
    void *clock;
    uint64_t generation, last_now, deadline;
    tb_phase phase;
    int first_error;
} tb_binding;

tb_status tb_init(tb_binding *b, lo_mutex_fn lock, lo_mutex_fn unlock, void *mutex,
                  tb_now_fn now, void *clock);
/* Borrowed context: no release until observer reclaim, plus any other fences
 * required by the owner of that context. Source never changes after binding. */
tb_status tb_bind(tb_binding *b, lh_handoff *h, lh_key key, lo_callback callback,
                  void *context, tb_source *source);
lo_status tb_publish(tb_source src, const tb_snapshot *snapshot, tb_enqueue_fn enqueue, void *queue);
lo_status tb_deliver(lo_observer *registry, const tb_item *item);
lo_status tb_drop(lo_observer *registry, const tb_item *item);
/* Owner has separately reported execution stopped. Strict deadline: even zero
 * outstanding tickets observed at/after deadline are not proof of timely drain. */
tb_status tb_begin(tb_binding *b, lh_key key, uint64_t deadline);
tb_status tb_poll(tb_binding *b, lh_key key);
/* Observer-only ownership return. Never creates a full drain or close permit. */
tb_status tb_take_observer_context(tb_binding *b, lh_key key, void **context);

#endif
