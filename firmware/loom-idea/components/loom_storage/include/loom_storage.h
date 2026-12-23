#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "claw_paths.h"
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

/* The storage owner only resolves already-mounted roots.  It never formats,
 * creates directories, or initializes a second Board Manager device. */
#define LOOM_STORAGE_DATA_PATH "/nand"
#define LOOM_STORAGE_SYSTEM_PATH "/system"

typedef esp_err_t (*loom_storage_get_device_handle_fn)(const char *name,
                                                        void **handle);
typedef esp_err_t (*loom_storage_get_space_fn)(void *handle,
                                                uint64_t *total_bytes,
                                                uint64_t *free_bytes);
typedef esp_err_t (*loom_storage_set_path_fn)(claw_path_root_t root,
                                               const char *path);
typedef esp_err_t (*loom_storage_set_space_provider_fn)(
    claw_path_root_t root, claw_path_space_provider_t provider, void *ctx);

/* Injectable seams keep the host contract test independent of IDF hardware;
 * production uses the real Board Manager, NAND and claw_paths functions. */
typedef struct {
    loom_storage_get_device_handle_fn get_device_handle;
    loom_storage_get_space_fn get_space;
    loom_storage_set_path_fn set_path;
    loom_storage_set_space_provider_fn set_space_provider;
} loom_storage_ops_t;

typedef struct {
    esp_err_t result;
    uint64_t total_bytes;
    uint64_t free_bytes;
    const char *data_path;
    const char *system_path;
    bool init_attempted;
    bool ready;
    /* False until the fixed SYSTEM image and Runtime assets are mounted. */
    bool system_resources_ready;
} loom_storage_report_t;

/* Production entry point.  It is one-shot and failure-closed. */
esp_err_t loom_storage_init(void);

/* Test seam used by the offline contract verifier.  Do not call from firmware
 * application code; it consumes the same one-shot state as loom_storage_init. */
esp_err_t loom_storage_init_with_ops(const loom_storage_ops_t *ops,
                                     const char *data_path,
                                     const char *system_path);

esp_err_t loom_storage_status(loom_storage_report_t *report);

/* Pure path contract used by both the production owner and host tests. */
bool loom_storage_path_valid(const char *path);

#ifdef __cplusplus
}
#endif
