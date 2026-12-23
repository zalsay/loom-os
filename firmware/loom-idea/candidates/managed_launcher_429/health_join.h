#ifndef LOOM429_HEALTH_JOIN_H
#define LOOM429_HEALTH_JOIN_H

#include "../managed_launcher_413/health_gate.h"
#include "../managed_launcher_416/receipt.h"
#include "../managed_launcher_418/proof.h"

/* All fields of live originate from the native lifecycle owner. The request
 * supplies only a correlation epoch, never this owner or the ledgers. */
typedef struct {
    loom_launcher_epoch_t epoch;
    loom418_owner_t owner;
} loom429_live_t;

/* Zero-init once per boot. Candidate only: no firmware target uses this API.
 * The caller serializes the ledgers, this state, and confirm/invalidation as
 * one owner transaction. No callback under LVGL/portMUX/renderer locks. A real
 * adapter must establish that transaction; sampling under separate locks is
 * not sufficient. The commit callback must not perform lifecycle transitions. */
typedef struct {
    loom_health_gate_t gate;
    loom429_live_t bound;
    loom416_ledger_t *display;
    const loom418_proof_t *lua;
    uint64_t frame_epoch;
    bool invalidated;
} loom429_join_t;

/* Capture this trial's first armed frame before it is rendered. No writes. */
loom_health_result_t loom429_begin(loom429_join_t *, loom429_live_t,
                                    loom416_ledger_t *, const loom418_proof_t *,
                                    uint64_t now_ms, uint64_t deadline_ms);
/* Native lifecycle only: terminal even if revocation precedes begin. */
void loom429_invalidate(loom429_join_t *);
/* Entered only by an explicit confirmation request. The underlying gate
 * guarantees one attempted commit, including a failure with uncertain effects. */
loom_health_result_t loom429_confirm(loom429_join_t *, loom_launcher_epoch_t request,
                                      loom429_live_t live, uint64_t now_ms,
                                      loom_health_commit_fn, void *ctx);
#endif
