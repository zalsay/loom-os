/*
 * SPDX-FileCopyrightText: 2026 Loom OS contributors
 * SPDX-License-Identifier: Apache-2.0
 */
#pragma once

#include "esp_err.h"
#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

/**
 * Attempt the opt-in stable DATA bootstrap once after Claw and DATA recovery
 * are ready. The script path is firmware-fixed; user config only enables it.
 */
esp_err_t loom_runtime_boot_start(void);
/** Authenticated native start; same fixed bootstrap, once per boot, no replacement. */
esp_err_t loom_runtime_boot_request_start(void);
void loom_runtime_boot_status(bool *ready, bool *attempted, bool *submitted);

#ifdef __cplusplus
}
#endif
