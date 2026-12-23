#ifndef LOOM_DISPLAY_PUBLICATION_H
#define LOOM_DISPLAY_PUBLICATION_H

#include <stdbool.h>
#include <stdint.h>
#include <stdatomic.h>

typedef enum { LOOM_PUB_EMPTY, LOOM_PUB_ACTIVE, LOOM_PUB_HANDOFF, LOOM_PUB_FAULT } loom_pub_phase_t;
typedef enum { LOOM_PUB_OK, LOOM_PUB_BUSY, LOOM_PUB_CLOSED, LOOM_PUB_EXHAUSTED, LOOM_PUB_INVALID } loom_pub_result_t;

typedef struct {
    uintptr_t producer; /* identity only; never dereferenced by this module */
    uint32_t generation;
    loom_pub_phase_t phase;
    int operation_error, cleanup_error, restore_error;
    uint32_t cleanup_step, flags;
} loom_pub_state_t;

typedef struct {
    loom_pub_state_t state;
    uint32_t version;
    bool terminal; /* independent sticky close latch, not part of the payload */
} loom_pub_view_t;

/* Internal storage is visible for static allocation, NOT direct application use.
 * Initialize once before sharing; never copy, memset, reinitialize or free while
 * any caller may access it. All shared payload fields must remain atomic. */
typedef struct {
    atomic_flag writer;
    _Atomic(uint32_t) version;
    atomic_bool terminal;
    _Atomic(uintptr_t) producer;
    _Atomic(uint32_t) generation, phase, cleanup_step, flags;
    atomic_int operation_error, cleanup_error, restore_error;
} loom_display_publication_t;

bool loom_pub_init(loom_display_publication_t *p);
loom_pub_result_t loom_pub_publish(loom_display_publication_t *p, const loom_pub_state_t *state);
loom_pub_result_t loom_pub_read(const loom_display_publication_t *p, loom_pub_view_t *out);
bool loom_pub_validate(const loom_display_publication_t *p, uintptr_t producer, uint32_t generation);
void loom_pub_close(loom_display_publication_t *p);

#endif
