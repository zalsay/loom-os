/* Isolated S31 integration; this file is not selected by production CMake. */
#include "health_gate.h"

#include "esp_iris.h"
#include "esp_log.h"
#include "esp_ota_ops.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "iris_ota_support.h"
#include "sdkconfig.h"

#include <stdatomic.h>

#if CONFIG_ESP_MOSAICO_APP_AUTO_ACCEPT
#error "Managed Launcher never enables automatic health acceptance"
#endif

enum {
    LOOM_MANAGED_HEALTH_SERVICE = 0x4c48,
    LOOM_MANAGED_ACCEPT = 1,
    LOOM_MANAGED_EPOCH_BYTES = 16,
};

enum permit_phase { PERMIT_NONE, PERMIT_PLATFORM, PERMIT_OTA, PERMIT_SPENT };

static const char *const TAG = "loom_managed415";
/* No trusted producer is connected in 415. Gate intentionally stays
 * unarmed; no pre-acceptor can treat baseline or setup as proof. */
static loom_health_gate_t gate;
static SemaphoreHandle_t lock;
static atomic_uintptr_t commit_owner;
static atomic_int commit_permit;

extern void loom_launcher_405_run(void);
extern esp_err_t __real_esp_iris_platform_mark_healthy(void);
extern esp_err_t __real_esp_ota_mark_app_valid_cancel_rollback(void);

static bool consume(int from, int to)
{
    uintptr_t task = (uintptr_t)xTaskGetCurrentTaskHandle();
    return task && task == atomic_load(&commit_owner) &&
           atomic_compare_exchange_strong(&commit_permit, &from, to);
}

/* ESP-Iris accepts ESP_ERR_NOT_SUPPORTED as an omitted platform action.
 * Hard denial here is necessary to avoid both announced HEALTHY and writes. */
esp_err_t __wrap_esp_iris_platform_mark_healthy(void)
{
    if (!consume(PERMIT_PLATFORM, PERMIT_OTA))
        return ESP_ERR_INVALID_STATE;
    esp_err_t err = __real_esp_iris_platform_mark_healthy();
    /* A stock platform call must have consumed the low-level write permit. */
    int last = atomic_exchange(&commit_permit, PERMIT_NONE);
    if (err == ESP_ERR_NOT_SUPPORTED || (err == ESP_OK && last != PERMIT_SPENT))
        return ESP_ERR_INVALID_STATE;
    return err;
}

/* Guard direct SDK callers as well as the ordinary Iris route. No other
 * object in this candidate may reference the real validator. */
esp_err_t __wrap_esp_ota_mark_app_valid_cancel_rollback(void)
{
    if (!consume(PERMIT_OTA, PERMIT_SPENT))
        return ESP_ERR_INVALID_STATE;
    return __real_esp_ota_mark_app_valid_cancel_rollback();
}

static bool commit_via_iris(void *ctx)
{
    (void)ctx;
    uintptr_t owner = (uintptr_t)xTaskGetCurrentTaskHandle();
    if (!owner)
        return false;
    atomic_store(&commit_owner, owner);
    atomic_store(&commit_permit, PERMIT_PLATFORM);
    esp_err_t err = esp_iris_mark_healthy();
    int last = atomic_exchange(&commit_permit, PERMIT_NONE);
    atomic_store(&commit_owner, 0);
    return err == ESP_OK && last == PERMIT_NONE;
}

static uint64_t load_le(const uint8_t *p, unsigned bytes)
{
    uint64_t value = 0;
    for (unsigned i = 0; i < bytes; ++i)
        value |= (uint64_t)p[i] << (i * 8);
    return value;
}

static esp_err_t explicit_accept_rpc(const esp_iris_rpc_request_t *request,
                                     uint8_t *response, size_t capacity,
                                     size_t *response_size, void *ctx)
{
    (void)response;
    (void)capacity;
    (void)ctx;
    if (!response_size)
        return ESP_ERR_INVALID_ARG;
    *response_size = 0;
    if (!request || request->service_id != LOOM_MANAGED_HEALTH_SERVICE ||
        request->method_id != LOOM_MANAGED_ACCEPT || !request->payload)
        return ESP_ERR_INVALID_ARG;
    if (request->payload_size != LOOM_MANAGED_EPOCH_BYTES)
        return ESP_ERR_INVALID_SIZE;
    const uint8_t *p = request->payload;
    const loom_launcher_epoch_t epoch = {
        .boot = load_le(p, 8), .job = (uint32_t)load_le(p + 8, 4),
        .lease = (uint32_t)load_le(p + 12, 4),
    };
    if (!epoch.boot || !epoch.job || !epoch.lease)
        return ESP_ERR_INVALID_ARG;
    if (xSemaphoreTake(lock, 0) != pdTRUE)
        return ESP_ERR_TIMEOUT;
    const loom_health_result_t result = loom_health_accept(
        &gate, epoch, (uint64_t)esp_timer_get_time() / 1000, commit_via_iris, NULL);
    xSemaphoreGive(lock);
    if (result == LOOM_HEALTH_OK)
        return ESP_OK;
    return result == LOOM_HEALTH_COMMIT_FAILED ? ESP_FAIL : ESP_ERR_INVALID_STATE;
}

void app_main(void)
{
    ESP_ERROR_CHECK(esp_iris_boot_probe());
    lock = xSemaphoreCreateMutex();
    ESP_ERROR_CHECK(lock ? ESP_OK : ESP_ERR_NO_MEM);
    ESP_ERROR_CHECK(esp_iris_rpc_register(LOOM_MANAGED_HEALTH_SERVICE, LOOM_MANAGED_ACCEPT,
                                        explicit_accept_rpc, NULL));
    iris_ota_support_start();
    ESP_LOGI(TAG, "Iris maintenance started; Launcher proof producers not connected; acceptance locked");
    /* The existing Launcher retains its resident renderer/task ownership.
     * Its failure does not stop the already-running Iris workers. */
    loom_launcher_405_run();
}
