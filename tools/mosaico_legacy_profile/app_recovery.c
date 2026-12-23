// Isolated legacy factory-layout health receipt; no OTA rollback capability.
#include "app_recovery.h"
#include "esp_log.h"
#include "esp_ota_ops.h"
#include <string.h>

esp_err_t app_recovery_mark_healthy(void)
{
    const esp_partition_t *running = esp_ota_get_running_partition();
    if (running == NULL || running->type != ESP_PARTITION_TYPE_APP ||
            running->subtype != ESP_PARTITION_SUBTYPE_APP_FACTORY ||
            running->address != 0x20000 || running->size != 0x7d0000 ||
            strcmp(running->label, "factory") != 0) {
        return ESP_ERR_INVALID_STATE;
    }
    ESP_LOGI("app_recovery", "Legacy factory startup reached health gate; no OTA rollback slot");
    return ESP_OK;
}
