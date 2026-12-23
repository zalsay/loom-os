#include "loom_rpc.h"
#include "loom_platform.h"
#include "iris_ota_support.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "sdkconfig.h"

static loom_control_t control;
static SemaphoreHandle_t lock;
static uint64_t now_ms(void) { return (uint64_t)esp_timer_get_time() / 1000; }

static esp_err_t rpc(const esp_iris_rpc_request_t *r, uint8_t *out,
                    size_t capacity, size_t *size, void *ctx)
{
    (void)ctx;
    *size = 0;
    if (xSemaphoreTake(lock, 0) != pdTRUE) return ESP_ERR_TIMEOUT;
    esp_err_t result = loom_rpc_dispatch(&control, r, now_ms(), out, capacity, size);
    xSemaphoreGive(lock);
    return result;
}

void app_main(void)
{
    /* Probe before platform init; the official retained recovery adapter owns
     * crash attribution, inventory and recovery. No NVS erase fallback. */
    ESP_ERROR_CHECK(esp_iris_boot_probe());
    lock = xSemaphoreCreateMutex();
    ESP_ERROR_CHECK(lock ? ESP_OK : ESP_ERR_NO_MEM);
    loom_control_init(&control, loom_platform_init());
    loom_control_set_diagnostic_start(&control, loom_platform_start_allowed());
    for (uint16_t method = LOOM_RPC_STATUS; method <= LOOM_RPC_RESULT; ++method)
        ESP_ERROR_CHECK(esp_iris_rpc_register(LOOM_IRIS_SERVICE, method, rpc, NULL));
    iris_ota_support_start();
#if CONFIG_LOOM_IDEA_AUTOSTART
    uint32_t job = 0;
    xSemaphoreTake(lock, portMAX_DELAY);
    /* Diagnostic START is manual-only, even if this option is enabled. */
    int submitted = control.diagnostic_start_allowed ? LOOM_UNSUPPORTED :
        loom_control_submit(&control, UINT32_MAX, LOOM_OP_START, 0,
                            now_ms(), 10000, &job);
    xSemaphoreGive(lock);
    ESP_LOGI("loom_idea", "autostart enqueue result=%d job=%lu", submitted, (unsigned long)job);
#endif
    ESP_LOGI("loom_idea", "Iris ready; capabilities=%lu; Runtime NOT verified",
             (unsigned long)control.capabilities);
    for (;;) {
        loom_job_t job;
        xSemaphoreTake(lock, portMAX_DELAY);
        bool taken = loom_control_take(&control, now_ms(), &job);
        xSemaphoreGive(lock);
        if (taken) {
            /* Platform work is outside the RPC worker and control mutex. A
             * real Lua provider must dispatch to its own existing owner thread. */
            int result = job.operation == LOOM_OP_START ?
                loom_platform_start(job.expires_ms) :
                loom_platform_test(job.test_id, job.expires_ms);
            if (now_ms() >= job.expires_ms) result = LOOM_EXPIRED;
            xSemaphoreTake(lock, portMAX_DELAY);
            (void)loom_control_finish(&control, job.id, result);
            xSemaphoreGive(lock);
        }
        if (loom_platform_runtime_verified()) {
            xSemaphoreTake(lock, portMAX_DELAY);
            (void)loom_control_verify_runtime(&control);
            xSemaphoreGive(lock);
        }
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}
