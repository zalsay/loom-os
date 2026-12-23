#include "recovery_status.h"
#include "esp_heap_caps.h"
#include "esp_iris.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

typedef struct {
    loom454_phase_t phase;
    loom453_result_t report;
} cached_status_t;

/* Leaf lock: record copies only. No UI locks, blocking I/O, allocation or
 * task operations while held. The RPC only copies already-published data. */
static portMUX_TYPE status_lock = portMUX_INITIALIZER_UNLOCKED;
static cached_status_t current;
static loom451_expected_image_t pending;

static void publish(loom454_phase_t phase, loom453_result_t report)
{
    portENTER_CRITICAL(&status_lock);
    current = (cached_status_t){phase, report};
    portEXIT_CRITICAL(&status_lock);
}

static esp_err_t status_rpc(const esp_iris_rpc_request_t *request, uint8_t *response,
                            size_t capacity, size_t *response_size, void *unused)
{
    (void)unused;
    if (!response_size) return ESP_ERR_INVALID_ARG;
    *response_size = 0;
    if (!request || !response || request->service_id != LOOM454_STATUS_SERVICE ||
        request->method_id != LOOM454_READ) return ESP_ERR_INVALID_ARG;
    if (request->payload_size || capacity < LOOM454_RESPONSE_SIZE) return ESP_ERR_INVALID_SIZE;

    portENTER_CRITICAL(&status_lock);
    const cached_status_t local = current;
    portEXIT_CRITICAL(&status_lock);

    uint8_t fields[LOOM454_RESPONSE_SIZE] = {1, (uint8_t)local.phase, 0, 0, 0, 0};
    if (local.phase == LOOM454_REPORT_READY) {
        fields[2] = (uint8_t)local.report.status;
        fields[3] = (uint8_t)local.report.observation;
        switch (local.report.status) {
        case LOOM453_OTA_BEFORE_UNAVAILABLE:
        case LOOM453_OTA_AFTER_UNAVAILABLE:
            fields[4] = 1;
            fields[5] = (uint8_t)local.report.ota_status;
            break;
        case LOOM453_METADATA_UNAVAILABLE:
            fields[4] = 2;
            fields[5] = (uint8_t)local.report.metadata_status;
            break;
        default: break;
        }
    }
    for (unsigned i = 0; i < LOOM454_RESPONSE_SIZE; ++i) response[i] = fields[i];
    *response_size = sizeof(fields);
    return ESP_OK;
}

static void observe_task(void *unused)
{
    (void)unused;
    portENTER_CRITICAL(&status_lock);
    const loom451_expected_image_t expected = pending;
    portEXIT_CRITICAL(&status_lock);
    uint8_t *scratch = heap_caps_malloc(LOOM452_PAGE_SIZE, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    if (scratch) {
        const loom453_result_t report = loom453_observe_recovery(&expected, scratch);
        heap_caps_free(scratch);
        publish(LOOM454_REPORT_READY, report);
    } else {
        publish(LOOM454_NO_SCRATCH, (loom453_result_t){0});
    }
    vTaskDelete(NULL);
}

static bool nonzero(const uint8_t digest[32])
{
    for (unsigned i = 0; i < 32; ++i) if (digest[i]) return true;
    return false;
}

esp_err_t loom454_start(void)
{
    const esp_err_t status = esp_iris_rpc_register(LOOM454_STATUS_SERVICE, LOOM454_READ, status_rpc, NULL);
    if (status != ESP_OK) return status;
    loom451_expected_image_t expected = {0};
    if (!loom454_load_boot_receipt(&expected)) return ESP_OK;
    if (!nonzero(expected.image_sha256) || !nonzero(expected.elf_sha256)) {
        publish(LOOM454_IDENTITY_INVALID, (loom453_result_t){0});
        return ESP_OK;
    }
    portENTER_CRITICAL(&status_lock);
    pending = expected;
    current = (cached_status_t){.phase = LOOM454_QUEUED};
    portEXIT_CRITICAL(&status_lock);
    if (xTaskCreate(observe_task, "loom_recovery", 8192, NULL, tskIDLE_PRIORITY + 1, NULL) != pdPASS)
        publish(LOOM454_START_FAILED, (loom453_result_t){0});
    return ESP_OK;
}
