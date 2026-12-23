#include "sysmeta_reader.h"

#include "esp_partition.h"
#include "sdkconfig.h"

#if !CONFIG_NVS_ENCRYPTION
static bool read_page(void *ctx, uint32_t offset, uint8_t page[LOOM452_PAGE_SIZE])
{
    return esp_partition_read(ctx, offset, page, LOOM452_PAGE_SIZE) == ESP_OK;
}
#endif

loom452_keys_t loom452_read_sysmeta(uint8_t scratch[LOOM452_PAGE_SIZE])
{
    if (!scratch) return (loom452_keys_t){.status = LOOM452_BAD_ARGUMENT};
#if CONFIG_NVS_ENCRYPTION
    return (loom452_keys_t){.status = LOOM452_UNSUPPORTED};
#else
    const esp_partition_t *p = esp_partition_find_first(ESP_PARTITION_TYPE_DATA,
        ESP_PARTITION_SUBTYPE_DATA_NVS, "sysmeta");
    if (!p || p->address != 0xc000 || p->size != LOOM452_SYSMETA_SIZE ||
        p->erase_size != LOOM452_PAGE_SIZE)
        return (loom452_keys_t){.status = LOOM452_LAYOUT};
    if (p->encrypted) return (loom452_keys_t){.status = LOOM452_UNSUPPORTED};
    return loom452_parse_sysmeta(read_page, (void *)p, scratch);
#endif
}
