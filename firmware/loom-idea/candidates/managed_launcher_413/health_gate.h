#ifndef LOOM_MANAGED_LAUNCHER_HEALTH_GATE_H
#define LOOM_MANAGED_LAUNCHER_HEALTH_GATE_H

#include <stdbool.h>
#include <stdint.h>

/* Values originate in trusted native owners, not Lua stage marks or RPC
 * payload evidence. A new boot must supply a new boot identity and state. */
typedef struct {
    uint64_t boot;
    uint32_t job;
    uint32_t lease;
} loom_launcher_epoch_t;

typedef enum {
    LOOM_PROOF_LAUNCHER_TRANSFER = 1,
    LOOM_PROOF_LUA_RUNNING = 2,
    LOOM_PROOF_TOUCH_DISPATCH = 4,
} loom_launcher_proof_t;

typedef enum {
    LOOM_HEALTH_OK,
    LOOM_HEALTH_WAIT,
    LOOM_HEALTH_MISMATCH,
    LOOM_HEALTH_INVALID,
    LOOM_HEALTH_CLOSED,
    LOOM_HEALTH_COMMIT_FAILED,
} loom_health_result_t;

typedef enum {
    LOOM_GATE_UNUSED, LOOM_GATE_PENDING, LOOM_GATE_COMMITTING,
    LOOM_GATE_ACCEPTED, LOOM_GATE_CLOSED, LOOM_GATE_COMMIT_FAILED,
} loom_gate_state_t;

typedef struct {
    loom_launcher_epoch_t epoch;
    uint64_t last_ms, deadline_ms;
    unsigned proofs;
    loom_gate_state_t state;
} loom_health_gate_t;

/* Contract: zero-init once per boot, then serialize calls with the native
 * lifecycle owner. Match the still-live owners and consume their invalidation
 * events before acceptance. This module does not provide that serialization,
 * clock, identity, receipts, or Iris/OTA integration itself. */
loom_health_result_t loom_health_begin(loom_health_gate_t *gate,
                                      loom_launcher_epoch_t epoch,
                                      uint64_t now_ms, uint64_t deadline_ms);
loom_health_result_t loom_health_record(loom_health_gate_t *gate,
                                       loom_launcher_epoch_t epoch, uint64_t now_ms,
                                       loom_launcher_proof_t proof, bool success);
/* Also called on exit, crash, or lease/owner loss. Never rearm in this boot. */
loom_health_result_t loom_health_invalidate(loom_health_gate_t *gate,
                                           loom_launcher_epoch_t epoch);

/* Only the explicit acceptance route may call this. The callback returns true
 * only if the whole commit succeeded. Any failure, including a possible
 * partial write, is terminal and is not automatically retried. */
typedef bool (*loom_health_commit_fn)(void *ctx);
loom_health_result_t loom_health_accept(loom_health_gate_t *gate,
                                       loom_launcher_epoch_t epoch, uint64_t now_ms,
                                       loom_health_commit_fn commit, void *ctx);
#endif
