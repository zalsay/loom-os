#ifndef LOOM472_HANDOFF_H
#define LOOM472_HANDOFF_H

#include "../managed_launcher_471/observer.h"
#include <stddef.h>

#define LOOM472_RECORD_SIZE 136u

/* Install-control task must deliver this independently of record bytes.
 * It pins the expected record and the exact new Iris boot for this one
 * observation. No RPC, Lua or STATUS-only source may construct it. */
typedef struct {
    uint8_t record_sha256[32];
    uint64_t activated_iris_boot;
} loom472_activation_t;

/* Native task context; caller owns disjoint buffers and holds no UI locks.
 * Checks only the approved identity and invokes the existing read-only path.
 * Does not persist metadata, authorize writes or report HEALTHY. */
bool loom472_observe_bound(const loom472_activation_t *, const uint8_t *record, size_t size,
                           uint8_t scratch[LOOM452_PAGE_SIZE], loom470_readback_t *);

/* SHA-256 adapter; failure must leave the caller closed. */
bool loom472_sha256(const uint8_t *, size_t, uint8_t digest[32]);

#endif
