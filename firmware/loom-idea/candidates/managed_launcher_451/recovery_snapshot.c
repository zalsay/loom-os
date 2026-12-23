#include "recovery_snapshot.h"

#include <string.h>
#include "bootloader_common.h"
#include "esp_app_desc.h"
#include "esp_ota_ops.h"
#include "esp_partition.h"

#define SECTOR_SIZE UINT32_C(0x1000)

_Static_assert(sizeof(esp_ota_select_entry_t) == 32, "unexpected OTA entry ABI");
_Static_assert(sizeof(((esp_app_desc_t *)0)->app_elf_sha256) == 32, "unexpected app descriptor ABI");

static bool has_digest(const uint8_t digest[32])
{
    for (size_t i = 0; i < 32; i++)
        if (digest[i] != 0) return true;
    return false;
}

static bool matches(const esp_partition_t *p, const char *label, uint32_t addr, uint32_t size)
{
    return p && strcmp(p->label, label) == 0 && p->address == addr &&
           p->size == size && p->erase_size == SECTOR_SIZE;
}

static bool read_sectors(const esp_partition_t *ota, esp_ota_select_entry_t entries[2])
{
    return esp_partition_read(ota, 0, &entries[0], sizeof(entries[0])) == ESP_OK &&
           esp_partition_read(ota, ota->erase_size, &entries[1], sizeof(entries[1])) == ESP_OK;
}

static loom451_capture_t unavailable(loom451_status_t status)
{
    return (loom451_capture_t){.status = status};
}

loom451_capture_t loom451_read_recovery(const loom451_expected_image_t *expected)
{
    if (!expected || !has_digest(expected->image_sha256) || !has_digest(expected->elf_sha256))
        return unavailable(LOOM451_EXPECTED_MISSING);

    const esp_partition_t *app = esp_partition_find_first(ESP_PARTITION_TYPE_APP,
        ESP_PARTITION_SUBTYPE_APP_OTA_0, NULL);
    const esp_partition_t *ota = esp_partition_find_first(ESP_PARTITION_TYPE_DATA,
        ESP_PARTITION_SUBTYPE_DATA_OTA, NULL);
    const esp_partition_t *meta = esp_partition_find_first(ESP_PARTITION_TYPE_DATA,
        ESP_PARTITION_SUBTYPE_DATA_NVS, "sysmeta");
    if (!matches(app, "main_app", LOOM450_MAIN_APP_ADDR, 0x1f0000) ||
        !matches(ota, "otadata", 0x9000, 0x2000) ||
        !matches(meta, "sysmeta", 0xc000, 0x14000) ||
        app->flash_chip != ota->flash_chip || app->flash_chip != meta->flash_chip ||
        esp_ota_get_app_partition_count() != 1)
        return unavailable(LOOM451_LAYOUT_MISMATCH);

    if (esp_ota_get_running_partition() != app)
        return unavailable(LOOM451_SLOT_MISMATCH);
    const esp_app_desc_t *desc = esp_app_get_description();
    if (!desc || memcmp(desc->app_elf_sha256, expected->elf_sha256, 32) != 0)
        return unavailable(LOOM451_IMAGE_MISMATCH);
    uint8_t actual[32];
    if (esp_partition_get_sha256(app, actual) != ESP_OK)
        return unavailable(LOOM451_IMAGE_READ_FAILED);
    if (memcmp(actual, expected->image_sha256, 32) != 0)
        return unavailable(LOOM451_IMAGE_MISMATCH);

    esp_ota_select_entry_t first[2], second[2];
    if (!read_sectors(ota, first))
        return unavailable(LOOM451_OTADATA_READ_FAILED);
    const int active = bootloader_common_get_active_otadata(first);
    if (active < 0 || active > 1 || first[active].ota_seq == 0)
        return unavailable(LOOM451_NO_ACTIVE_RECORD);
    /* The one OTA subtype is ota_0, so every usable sequence selects it.
     * The SDK boot-partition fallback alone is not proof of an active record. */
    if (esp_ota_get_boot_partition() != app)
        return unavailable(LOOM451_SLOT_MISMATCH);
    loom450_ota_state_t state;
    switch (first[active].ota_state) {
    case ESP_OTA_IMG_PENDING_VERIFY: state = LOOM450_OTA_PENDING; break;
    case ESP_OTA_IMG_VALID: state = LOOM450_OTA_VALID; break;
    default: return unavailable(LOOM451_OTA_STATE_UNSUPPORTED);
    }

    if (!read_sectors(ota, second))
        return unavailable(LOOM451_OTADATA_READ_FAILED);
    if (memcmp(first, second, sizeof(first)) != 0)
        return unavailable(LOOM451_OBSERVATION_CHANGED);

    /* The pinned NVS getter can mutate a corrupt page even on a read-only
     * handle. Do not open it or translate unknown keys into ABSENT. */
    return (loom451_capture_t){.status = LOOM451_RECOVERY_UNVERIFIED,
        .snapshot = {.expected_image = true, .running_addr = app->address,
            .boot_addr = app->address, .active_sequence = first[active].ota_seq, .ota = state,
            .last_good = {LOOM450_UNREAD, 0}, .target = {LOOM450_UNREAD, 0}}};
}
