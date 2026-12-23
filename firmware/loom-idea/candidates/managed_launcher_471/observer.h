#ifndef LOOM471_OBSERVER_H
#define LOOM471_OBSERVER_H

#include "../managed_launcher_470/confirmation.h"

/* Isolated native diagnostic, not an approval or an RPC. Call in a native
 * task with no UI, presenter or owner locks held. The caller must supply
 * independently pinned identity (451 image digest domain) and exclusive,
 * disjoint scratch/output storage. No shipping task calls this entry yet.
 * One read attempt per live Launcher trial; failure leaves output empty.
 * A returned observation never authorizes, writes, or publishes HEALTHY. */
bool loom471_observe(const loom470_boot_t *expected, uint8_t scratch[LOOM452_PAGE_SIZE],
                     loom470_readback_t *out);

#endif
