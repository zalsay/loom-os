#include "loom_display_publication.h"
#include <limits.h>
#include <stddef.h>

_Static_assert(sizeof(uint32_t) == sizeof(unsigned int), "32-bit atomic word required");
_Static_assert(ATOMIC_INT_LOCK_FREE == 2 && ATOMIC_BOOL_LOCK_FREE == 2 &&
               ATOMIC_POINTER_LOCK_FREE == 2, "nonblocking atomics required");

bool loom_pub_init(loom_display_publication_t *p)
{
    if (!p) return false;
    p->writer = (atomic_flag)ATOMIC_FLAG_INIT;
    atomic_init(&p->version, 0);
    atomic_init(&p->terminal, false);
    atomic_init(&p->producer, 0);
    atomic_init(&p->generation, 0);
    atomic_init(&p->phase, LOOM_PUB_EMPTY);
    atomic_init(&p->operation_error, 0);
    atomic_init(&p->cleanup_error, 0);
    atomic_init(&p->restore_error, 0);
    atomic_init(&p->cleanup_step, 0);
    atomic_init(&p->flags, 0);
    /* uint32_t/uintptr_t need not be the types named by the macros above. */
    bool supported = atomic_is_lock_free(&p->version) && atomic_is_lock_free(&p->producer) &&
        atomic_is_lock_free(&p->generation) && atomic_is_lock_free(&p->phase) &&
        atomic_is_lock_free(&p->operation_error) && atomic_is_lock_free(&p->terminal);
    if (!supported) atomic_store(&p->terminal, true);
    return supported;
}

void loom_pub_close(loom_display_publication_t *p)
{
    if (p) atomic_store_explicit(&p->terminal, true, memory_order_seq_cst);
}

static bool valid_state(const loom_pub_state_t *s)
{
    if (!s || s->phase < LOOM_PUB_EMPTY || s->phase > LOOM_PUB_FAULT) return false;
    if (s->phase == LOOM_PUB_ACTIVE || s->phase == LOOM_PUB_HANDOFF)
        return s->producer != 0 && s->generation != 0;
    return s->producer == 0 && s->generation == 0;
}

loom_pub_result_t loom_pub_publish(loom_display_publication_t *p, const loom_pub_state_t *s)
{
    if (!p || !valid_state(s)) return LOOM_PUB_INVALID;
    if (atomic_flag_test_and_set_explicit(&p->writer, memory_order_seq_cst)) return LOOM_PUB_BUSY;
    loom_pub_result_t result = LOOM_PUB_CLOSED;
    if (atomic_load_explicit(&p->terminal, memory_order_seq_cst)) goto done;
    uint32_t v = atomic_load_explicit(&p->version, memory_order_seq_cst);
    if ((v & 1u) || v >= UINT32_MAX - 1u) {
        loom_pub_close(p); /* permanently fail closed; no wraparound ABA */
        result = LOOM_PUB_EXHAUSTED;
        goto done;
    }
    atomic_store_explicit(&p->version, v + 1u, memory_order_seq_cst);
    atomic_store_explicit(&p->producer, s->producer, memory_order_seq_cst);
    atomic_store_explicit(&p->generation, s->generation, memory_order_seq_cst);
    atomic_store_explicit(&p->phase, s->phase, memory_order_seq_cst);
    atomic_store_explicit(&p->operation_error, s->operation_error, memory_order_seq_cst);
    atomic_store_explicit(&p->cleanup_error, s->cleanup_error, memory_order_seq_cst);
    atomic_store_explicit(&p->restore_error, s->restore_error, memory_order_seq_cst);
    atomic_store_explicit(&p->cleanup_step, s->cleanup_step, memory_order_seq_cst);
    atomic_store_explicit(&p->flags, s->flags, memory_order_seq_cst);
    atomic_store_explicit(&p->version, v + 2u, memory_order_seq_cst);
    result = atomic_load_explicit(&p->terminal, memory_order_seq_cst) ? LOOM_PUB_CLOSED : LOOM_PUB_OK;
done:
    atomic_flag_clear_explicit(&p->writer, memory_order_seq_cst);
    return result;
}

loom_pub_result_t loom_pub_read(const loom_display_publication_t *p, loom_pub_view_t *out)
{
    if (!p || !out) return LOOM_PUB_INVALID;
    uint32_t first = atomic_load_explicit(&p->version, memory_order_seq_cst);
    if (first & 1u) return LOOM_PUB_BUSY;
    loom_pub_view_t view;
    view.state.producer = atomic_load_explicit(&p->producer, memory_order_seq_cst);
    view.state.generation = atomic_load_explicit(&p->generation, memory_order_seq_cst);
    view.state.phase = (loom_pub_phase_t)atomic_load_explicit(&p->phase, memory_order_seq_cst);
    view.state.operation_error = atomic_load_explicit(&p->operation_error, memory_order_seq_cst);
    view.state.cleanup_error = atomic_load_explicit(&p->cleanup_error, memory_order_seq_cst);
    view.state.restore_error = atomic_load_explicit(&p->restore_error, memory_order_seq_cst);
    view.state.cleanup_step = atomic_load_explicit(&p->cleanup_step, memory_order_seq_cst);
    view.state.flags = atomic_load_explicit(&p->flags, memory_order_seq_cst);
    view.terminal = atomic_load_explicit(&p->terminal, memory_order_seq_cst);
    view.version = atomic_load_explicit(&p->version, memory_order_seq_cst);
    if (first != view.version) return LOOM_PUB_BUSY;
    *out = view; /* caller-owned output changes only on OK */
    return LOOM_PUB_OK;
}

bool loom_pub_validate(const loom_display_publication_t *p, uintptr_t producer, uint32_t generation)
{
    loom_pub_view_t v;
    return producer && generation && loom_pub_read(p, &v) == LOOM_PUB_OK && !v.terminal &&
        v.state.phase == LOOM_PUB_ACTIVE && v.state.producer == producer && v.state.generation == generation;
}
