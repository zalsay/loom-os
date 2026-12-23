#ifndef LOOM467_STARTUP_STATUS_H
#define LOOM467_STARTUP_STATUS_H

#include "esp_err.h"

enum {
    LOOM467_STATUS_SERVICE = 0x4c53,
    LOOM467_READ = 1,
    LOOM467_VERSION = 1,
    LOOM467_RESPONSE_SIZE = 20,
    LOOM467_PENDING = 0,
    LOOM467_OBSERVED = 1,
    LOOM467_FAILED = 2,
};

/* Register after starting Iris. Not a prerequisite for starting Launcher. */
esp_err_t loom467_register_startup_status(void);

#endif
