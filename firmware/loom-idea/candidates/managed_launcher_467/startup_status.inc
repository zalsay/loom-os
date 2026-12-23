/* Included in the native wiring unit to read the existing owner-locked latch.
 * No display, scheduler, storage, or Iris calls occur while copying it. */
#include "startup_status.h"
#include "esp_iris.h"

static void loom467_put_u64(uint8_t *output, uint64_t value)
{
    for (unsigned i = 0; i < 8; ++i)
        output[i] = (uint8_t)(value >> (8u * i));
}

static esp_err_t loom467_status_rpc(const esp_iris_rpc_request_t *request, uint8_t *response,
                                    size_t capacity, size_t *response_size, void *ctx)
{
    (void)ctx;
    if (!response_size) return ESP_ERR_INVALID_ARG;
    *response_size = 0;
    if (!request || !response || request->service_id != LOOM467_STATUS_SERVICE ||
        request->method_id != LOOM467_READ) return ESP_ERR_INVALID_ARG;
    if (request->payload_size || capacity < LOOM467_RESPONSE_SIZE) return ESP_ERR_INVALID_SIZE;

    portENTER_CRITICAL(&owner_lock);
    const loom462_startup_t check = startup_check;
    const uint64_t poll_ms = startup_observed_ms;
    portEXIT_CRITICAL(&owner_lock);

    /* This is Iris's per-boot ID, not the Launcher worker's private epoch.
     * The status getter only samples running Iris state and uptime. */
    esp_iris_status_t iris;
    esp_err_t err = esp_iris_get_status(&iris);
    if (err != ESP_OK) return err;
    if (!iris.started || !iris.boot_id) return ESP_ERR_INVALID_STATE;

    uint8_t state;
    switch (check) {
        case LOOM462_PENDING: state = LOOM467_PENDING; break;
        case LOOM462_OBSERVED: state = LOOM467_OBSERVED; break;
        case LOOM462_FAILED: state = LOOM467_FAILED; break;
        default: return ESP_ERR_INVALID_STATE;
    }
    if (state == LOOM467_OBSERVED ? (!poll_ms || poll_ms > iris.uptime_us / 1000u) : poll_ms != 0)
        return ESP_ERR_INVALID_STATE;

    response[0] = LOOM467_VERSION;
    response[1] = state;
    response[2] = response[3] = 0;
    loom467_put_u64(response + 4, iris.boot_id);
    loom467_put_u64(response + 12, poll_ms);
    *response_size = LOOM467_RESPONSE_SIZE;
    return ESP_OK;
}

esp_err_t loom467_register_startup_status(void)
{
    return esp_iris_rpc_register(LOOM467_STATUS_SERVICE, LOOM467_READ, loom467_status_rpc, NULL);
}
