/* Called once before starting the launcher. Mappings live until reboot.
 * No implicit writes to the old app or its UI partition. */
#ifndef LOOM624_HOST
#include "esp_ota_ops.h"
#include "esp_partition.h"
#include "tail_hashes.h"
#include <string.h>
extern bool loom_system_sha256(const unsigned char *, size_t, unsigned char [32]);
#endif

const unsigned char *loom624_system;
const unsigned char *loom624_ui;

static bool loom624_map(const char *name, unsigned subtype, uint32_t address,
                        size_t offset, size_t bytes, const unsigned char *expected,
                        const unsigned char **out, esp_partition_mmap_handle_t *handle)
{
    const esp_partition_t *p = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, subtype, name);
    const void *ptr = NULL;
    unsigned char hash[32];
    if (!p || p->address != address || p->size != 0x200000 || !p->readonly ||
        offset >= p->size || !bytes || bytes > p->size - offset ||
        esp_partition_mmap(p, offset, bytes, ESP_PARTITION_MMAP_DATA, &ptr, handle) != ESP_OK)
        return false;
    if (!ptr || !loom_system_sha256(ptr, bytes, hash) || memcmp(hash, expected, sizeof(hash))) {
        esp_partition_munmap(*handle);
        return false;
    }
    *out = ptr;
    return true;
}

static __attribute__((noinline)) bool loom624_mount(void)
{
    const esp_partition_t *app = esp_ota_get_running_partition();
    const unsigned char *system = NULL, *ui = NULL;
    esp_partition_mmap_handle_t hs, hu;
    if (!app || app->address != 0x500000 || app->size != 0x700000 ||
        app->subtype != ESP_PARTITION_SUBTYPE_APP_OTA_1 || strcmp(app->label, "loom_app"))
        return false;
    if (!loom624_map("loom_system", 0x42, 0xc00000, 0xd0000, SYSTEM_BYTES, system_hash, &system, &hs))
        return false;
    if (!loom624_map("loom_ui", 0x41, 0xe00000, 0, UI_BYTES, ui_hash, &ui, &hu)) {
        esp_partition_munmap(hs);
        return false;
    }
    loom624_system = system;
    loom624_ui = ui;
    return true;
}
