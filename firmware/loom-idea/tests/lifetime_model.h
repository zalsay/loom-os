#ifndef LOOM_HOST_LIFETIME_MODEL_H
#define LOOM_HOST_LIFETIME_MODEL_H
#include <stdatomic.h>

/* HOST MODEL ONLY. Keep storage stable/private; see LIFETIME.md. */
#define LM_CAPACITY 8u
typedef enum { LM_OK, LM_BUSY, LM_CLOSED, LM_INVALID, LM_FAILED, LM_UNSUPPORTED } lm_result;
typedef enum { LM_OPEN, LM_DRAINING, LM_DONE, LM_QUARANTINED } lm_state;
typedef enum { LM_QUIESCE, LM_DETACH_FENCE, LM_RESTORE, LM_DESTROY, LM_FINISHED } lm_step;
typedef int (*lm_action)(void *context);
typedef int (*lm_visitor)(void *resource, void *argument);
typedef struct {
    lm_action quiesce, detach_fence, restore, destroy;
} lm_ops;
typedef struct {
    atomic_uint gate;
    /* Immutable after successful init; never copied/reinitialized. */
    void *resource;
    void *context;
    lm_ops ops;
    /* Owner-only, serialized, never inspected by callbacks. */
    lm_state state;
    lm_step next_step;
    int operation_error, cleanup_error;
} lm_lifetime;

lm_result lm_init(lm_lifetime *, void *resource, void *context, const lm_ops *);
lm_result lm_visit(lm_lifetime *, lm_visitor, void *argument, int *visitor_result);
lm_result lm_begin_close(lm_lifetime *, int operation_error);
lm_result lm_advance(lm_lifetime *);
unsigned lm_pending(const lm_lifetime *);
#endif
