#pragma once

#include <stddef.h>

typedef enum {
    LOOM_SYSTEM_OK,
    LOOM_SYSTEM_INVALID_PATH,
    LOOM_SYSTEM_NOT_FOUND,
    LOOM_SYSTEM_INTEGRITY_ERROR,
    LOOM_SYSTEM_HASH_ERROR,
} loom_system_result_t;

typedef struct {
    const unsigned char *data;
    size_t size;
} loom_system_view_t;

/* Exact absolute /system/<pinned-name>. The length excludes a terminator;
 * embedded NULs are invalid. On failure a non-null view is cleared.
 * Success returns immutable image bytes, not a C string or a VFS handle.
 * This API has no writes, mounts, allocations, or DATA fallback of its own. */
loom_system_result_t loom_system_read(const char *path, size_t length,
                                      loom_system_view_t *view);

/* Read-only metadata used by the native Lua searcher.  The index is stable
 * for one generated SYSTEM snapshot and the returned name is immutable. */
size_t loom_system_asset_count(void);
const char *loom_system_asset_name(size_t index);
