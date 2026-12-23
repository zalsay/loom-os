#ifndef LOOM454_RECOVERY_STATUS_H
#define LOOM454_RECOVERY_STATUS_H

#include "../managed_launcher_453/recovery_observer.h"
#include "esp_err.h"

enum {
    LOOM454_STATUS_SERVICE = 0x4c52,
    LOOM454_READ = 1,
    LOOM454_RESPONSE_SIZE = 6,
};

typedef enum {
    LOOM454_WAIT_IDENTITY = 0, LOOM454_IDENTITY_INVALID = 1,
    LOOM454_QUEUED = 2, LOOM454_START_FAILED = 3,
    LOOM454_NO_SCRATCH = 4, LOOM454_REPORT_READY = 5,
} loom454_phase_t;

/* Called once from app_main after stock Iris startup. A registration failure
 * must not block the rest of the Runtime boot. */
esp_err_t loom454_start(void);

/* Only a native provider with independently verified trial/install identity
 * may return true. No RPC, live partition digest or self-description input. */
bool loom454_load_boot_receipt(loom451_expected_image_t *expected);

#endif
