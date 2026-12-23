#pragma once

#include "esp_err.h"

/* One production call site, in the native startup path after frame proof. */
esp_err_t loom_launcher_accept_once(void);
