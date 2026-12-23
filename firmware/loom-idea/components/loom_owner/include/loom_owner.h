#pragma once
#include "loom_control.h"

/* Serialized policy only. Tokens/clock/receipts are supplied by a trusted adapter.
 * No task lookup, locks, callbacks, backend calls or hardware verification. */
enum {
    LOOM_OWNER_UNBOUND = 0, LOOM_OWNER_IDLE, LOOM_OWNER_INITIALIZING,
    LOOM_OWNER_READY, LOOM_OWNER_PROBING, LOOM_OWNER_NEEDS_CLEANUP,
    LOOM_OWNER_CLEANING, LOOM_OWNER_CLOSED, LOOM_OWNER_QUARANTINED
};
enum { LOOM_OWNER_DISPLAY_TOUCH = LOOM_CAP_DISPLAY | LOOM_CAP_TOUCH,
       LOOM_OWNER_MAX_BUDGET_MS = 10000 };

/* Zero-initialize once. Keep private to the serialized owner adapter; do not
 * reset/rebind after an attempt, even if cleanup fails. Not a security sandbox. */
typedef struct {
    uintptr_t owner_token;
    uint64_t expires_ms, last_ms;
    uint32_t observed_caps;
    int state, result, cleanup_result;
    bool init_attempted, probe_attempted;
} loom_owner_t;

int loom_owner_bind(loom_owner_t *owner, uintptr_t token);
int loom_owner_begin_init(loom_owner_t *owner, uintptr_t actor,
                          uint64_t now_ms, uint32_t budget_ms);
int loom_owner_finish_init(loom_owner_t *owner, uintptr_t actor,
                           uint64_t now_ms, int result, uint32_t reported_caps);
int loom_owner_begin_probe(loom_owner_t *owner, uintptr_t actor, uint16_t test_id,
                           uint64_t now_ms, uint32_t budget_ms);
int loom_owner_finish_probe(loom_owner_t *owner, uintptr_t actor,
                            uint64_t now_ms, int result);
int loom_owner_poll(loom_owner_t *owner, uintptr_t actor, uint64_t now_ms);
/* quiesced is an adapter receipt, NOT a cancellation/stop implementation.
 * A supervisor must stop/join backend work before reporting true. */
int loom_owner_begin_cleanup(loom_owner_t *owner, uintptr_t actor, bool quiesced);
int loom_owner_finish_cleanup(loom_owner_t *owner, uintptr_t actor, int result);
uint32_t loom_owner_capabilities(const loom_owner_t *owner);
/* This module cannot verify a Launcher or Runtime; always false. */
bool loom_owner_runtime_verified(const loom_owner_t *owner);
