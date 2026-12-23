#include "recovery_status.h"

bool loom454_load_boot_receipt(loom451_expected_image_t *expected)
{
    (void)expected;
    /* Stock Recovery persists addresses, not independently verified hashes.
     * Do not treat the running app as its own reference. */
    return false;
}
