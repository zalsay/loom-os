#include "loom_system_assets.h"
#include "loom_system_sha256.h"

#include <string.h>

typedef struct {
    const char *path;
    const unsigned char *data;
    size_t size;
    unsigned char sha256[32];
} loom_system_asset_record_t;

#include "loom_system_assets_generated.h"

static bool valid_relative(const char *path, size_t length)
{
    if (length <= 4 || memcmp(path + length - 4, ".lua", 4) != 0)
        return false;
    bool segment = false;
    for (size_t i = 0; i < length - 4; ++i) {
        const char c = path[i];
        if ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_') {
            segment = true;
        } else if (c == '/' && segment) {
            segment = false;
        } else {
            return false;
        }
    }
    return segment;
}

loom_system_result_t loom_system_read(const char *path, size_t length,
                                      loom_system_view_t *view)
{
    static const char prefix[] = "/system/";
    const size_t prefix_length = sizeof(prefix) - 1;
    if (!view) return LOOM_SYSTEM_INVALID_PATH;
    *view = (loom_system_view_t){0};
    if (!path || length <= prefix_length || length > 191 ||
        memcmp(path, prefix, prefix_length) != 0 ||
        !valid_relative(path + prefix_length, length - prefix_length)) {
        return LOOM_SYSTEM_INVALID_PATH;
    }
    const char *name = path + prefix_length;
    const size_t name_length = length - prefix_length;
    for (size_t i = 0; i < LOOM_SYSTEM_ASSET_COUNT; ++i) {
        const loom_system_asset_record_t *entry = &loom_system_asset_records[i];
        if (strlen(entry->path) != name_length ||
            memcmp(entry->path, name, name_length) != 0) continue;
        unsigned char digest[32];
        if (!loom_system_sha256(entry->data, entry->size, digest))
            return LOOM_SYSTEM_HASH_ERROR;
        if (memcmp(digest, entry->sha256, sizeof(digest)) != 0)
            return LOOM_SYSTEM_INTEGRITY_ERROR;
        *view = (loom_system_view_t){.data = entry->data, .size = entry->size};
        return LOOM_SYSTEM_OK;
    }
    return LOOM_SYSTEM_NOT_FOUND;
}

size_t loom_system_asset_count(void)
{
    return LOOM_SYSTEM_ASSET_COUNT;
}

const char *loom_system_asset_name(size_t index)
{
    if (index >= LOOM_SYSTEM_ASSET_COUNT) return NULL;
    return loom_system_asset_records[index].path;
}
