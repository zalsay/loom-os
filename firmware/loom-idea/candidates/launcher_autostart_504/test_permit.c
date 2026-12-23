/* Real one-shot wrapper code. Stub calls simulate Iris/recovery/SDK, not Flash. */
#include <assert.h>
#include <stdlib.h>
#include "loom_diag_ota_deny.c"

static void *task = (void *)1;
static int scenario, platform_calls, ota_calls;
void *xTaskGetCurrentTaskHandle(void) { return task; }

esp_err_t __real_esp_ota_mark_app_valid_cancel_rollback(void)
{
    assert(task == (void *)1 && ++ota_calls == 1);
    if (scenario == 2) return ESP_ERR_INVALID_STATE;
    return ESP_OK;
}

esp_err_t __real_esp_iris_platform_mark_healthy(void)
{
    assert(task == (void *)1 && ++platform_calls == 1);
    if (scenario == 1) return ESP_ERR_NOT_SUPPORTED;
    if (scenario == 3) return ESP_OK; /* No SDK call: cannot publish HEALTHY. */
    task = (void *)2;
    assert(__wrap_esp_ota_mark_app_valid_cancel_rollback() == ESP_ERR_INVALID_STATE);
    task = (void *)1;
    const esp_err_t result = __wrap_esp_ota_mark_app_valid_cancel_rollback();
    assert(__wrap_esp_ota_mark_app_valid_cancel_rollback() == ESP_ERR_INVALID_STATE);
    return scenario == 4 ? ESP_ERR_INVALID_STATE : result; /* recovery write failure */
}

esp_err_t esp_iris_mark_healthy(void)
{
    if (scenario == 5) return ESP_OK;
    task = (void *)2;
    assert(__wrap_esp_iris_platform_mark_healthy() == ESP_ERR_INVALID_STATE);
    task = (void *)1;
    assert(__wrap_esp_ota_mark_app_valid_cancel_rollback() == ESP_ERR_INVALID_STATE);
    return __wrap_esp_iris_platform_mark_healthy();
}

int main(int argc, char **argv)
{
    assert(argc == 2);
    scenario = atoi(argv[1]);
    assert(__wrap_esp_iris_platform_mark_healthy() == ESP_ERR_INVALID_STATE);
    assert(loom_launcher_accept_once() == (scenario ? ESP_ERR_INVALID_STATE : ESP_OK));
    assert(loom_launcher_accept_once() == ESP_ERR_INVALID_STATE);
    assert(__wrap_esp_iris_platform_mark_healthy() == ESP_ERR_INVALID_STATE);
    assert(__wrap_esp_ota_mark_app_valid_cancel_rollback() == ESP_ERR_INVALID_STATE);
    assert(platform_calls == (scenario != 5));
    assert(ota_calls == (scenario != 1 && scenario != 3 && scenario != 5));
}
