#pragma once

#include <stdbool.h>

#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Register the immutable SYSTEM image at /system for legacy file loaders.
 * Only the pinned Lua files are visible; all write and directory operations
 * are rejected by the VFS. Registration is idempotent. */
esp_err_t loom_system_vfs_init(void);
esp_err_t loom_system_vfs_deinit(void);
bool loom_system_vfs_mounted(void);

#ifdef __cplusplus
}
#endif
