#include "esp_err.h"

/* Candidate only. The stock allow/accept path references this platform hook
 * from another object. No call to the real hook, OTA write, or metadata write.
 * NOT_SUPPORTED would allow Iris to publish HEALTHY, so use a hard error. */
esp_err_t __wrap_esp_iris_platform_mark_healthy(void);

esp_err_t __wrap_esp_iris_platform_mark_healthy(void)
{
    return ESP_ERR_INVALID_STATE;
}
