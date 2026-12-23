#pragma once

#include <stdint.h>
#include "esp_err.h"

typedef enum {
    CLAW_PATH_DATA = 0,
    CLAW_PATH_SYSTEM,
    CLAW_PATH_ROOT_MAX,
} claw_path_root_t;

typedef esp_err_t (*claw_path_space_provider_t)(void *ctx,
                                                uint64_t *total_bytes,
                                                uint64_t *free_bytes);

esp_err_t claw_paths_set(claw_path_root_t root, const char *path);
esp_err_t claw_paths_set_space_provider(claw_path_root_t root,
                                        claw_path_space_provider_t provider,
                                        void *ctx);
