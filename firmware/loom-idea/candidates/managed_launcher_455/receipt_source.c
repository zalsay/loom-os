#include "install_receipt.h"

bool loom455_load_handoff(loom455_handoff_t *handoff)
{
    (void)handoff;
    /* Stock Recovery stores addresses, not a signed post-install handoff.
     * No key enrollment or receipt delivery is configured for this build. */
    return false;
}
