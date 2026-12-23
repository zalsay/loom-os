/* Replaces the 503 deny object only in the 504 candidate.
 * Keep Iris' ordinary ACCEPT handler fail-closed on every other task. */
#include "loom_launcher_accept.h"
#include "esp_iris.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sdkconfig.h"
#include <stdbool.h>
#include <stdatomic.h>
#include <stdint.h>

#if CONFIG_ESP_MOSAICO_APP_AUTO_ACCEPT || !CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE
#error "504 requires rollback and forbids stock timer-based acceptance"
#endif

enum { CLOSED, IRIS, OTA, SPENT };
static atomic_flag attempted = ATOMIC_FLAG_INIT;
static atomic_uintptr_t owner;
static atomic_int permit;

esp_err_t __real_esp_iris_platform_mark_healthy(void);
esp_err_t __real_esp_ota_mark_app_valid_cancel_rollback(void);

static bool advance(int from, int to)
{
    const uintptr_t task = (uintptr_t)xTaskGetCurrentTaskHandle();
    return task && task == atomic_load(&owner) &&
           atomic_compare_exchange_strong(&permit, &from, to);
}

esp_err_t __wrap_esp_iris_platform_mark_healthy(void)
{
    if (!advance(IRIS, OTA))
        return ESP_ERR_INVALID_STATE;
    const esp_err_t result = __real_esp_iris_platform_mark_healthy();
    const int last = atomic_exchange(&permit, CLOSED);
    /* NOT_SUPPORTED would still make Iris report HEALTHY. */
    if (result == ESP_ERR_NOT_SUPPORTED || (result == ESP_OK && last != SPENT))
        return ESP_ERR_INVALID_STATE;
    return result;
}

esp_err_t __wrap_esp_ota_mark_app_valid_cancel_rollback(void)
{
    if (!advance(OTA, SPENT))
        return ESP_ERR_INVALID_STATE;
    return __real_esp_ota_mark_app_valid_cancel_rollback();
}

esp_err_t loom_launcher_accept_once(void)
{
    const uintptr_t task = (uintptr_t)xTaskGetCurrentTaskHandle();
    if (!task || atomic_flag_test_and_set(&attempted))
        return ESP_ERR_INVALID_STATE;
    atomic_store(&owner, task);
    atomic_store(&permit, IRIS);
    const esp_err_t result = esp_iris_mark_healthy();
    const int last = atomic_exchange(&permit, CLOSED);
    atomic_store(&owner, 0);
    return result == ESP_OK && last != CLOSED ? ESP_ERR_INVALID_STATE : result;
}
