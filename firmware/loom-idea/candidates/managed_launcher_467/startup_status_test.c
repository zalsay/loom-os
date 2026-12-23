#include "../managed_launcher_462/startup_check.h"
#include "esp_iris.h"

#include <assert.h>
#include <stdio.h>
#include <string.h>

static int owner_lock;
static loom462_startup_t startup_check;
static uint64_t startup_observed_ms;
static esp_iris_rpc_handler_t handler;
static esp_iris_status_t iris = {
    .started = true, .boot_id = UINT64_C(0xfedcba9876543210), .uptime_us = 999999,
};
static esp_err_t status_error = ESP_OK;
static unsigned status_calls;

#define portENTER_CRITICAL(lock) do { assert(*(lock) == 0); ++*(lock); } while (0)
#define portEXIT_CRITICAL(lock) do { assert(*(lock) == 1); --*(lock); } while (0)
#include "startup_status.inc"

esp_err_t esp_iris_get_status(esp_iris_status_t *out)
{
    assert(owner_lock == 0);
    ++status_calls;
    *out = iris;
    return status_error;
}

esp_err_t esp_iris_rpc_register(uint16_t service, uint16_t method,
                               esp_iris_rpc_handler_t fn, void *ctx)
{
    assert(service == 0x4c53 && method == 1 && fn && !ctx && !handler);
    handler = fn;
    return ESP_OK;
}

int main(void)
{
    assert(loom467_register_startup_status() == ESP_OK);
    esp_iris_rpc_request_t request = {.service_id = 0x4c53, .method_id = 1};
    uint8_t out[21];
    memset(out, 0xa5, sizeof(out));
    size_t size = 42;
    assert(handler(NULL, out, sizeof(out), &size, NULL) == ESP_ERR_INVALID_ARG && !size);
    assert(handler(&request, NULL, sizeof(out), &size, NULL) == ESP_ERR_INVALID_ARG && !size);
    assert(handler(&request, out, sizeof(out), NULL, NULL) == ESP_ERR_INVALID_ARG);
    request.method_id = 2;
    assert(handler(&request, out, sizeof(out), &size, NULL) == ESP_ERR_INVALID_ARG && !size);
    request.method_id = 1;
    request.service_id = 0x4c48;
    assert(handler(&request, out, sizeof(out), &size, NULL) == ESP_ERR_INVALID_ARG && !size);
    request.service_id = 0x4c53;
    request.payload_size = 1;
    assert(handler(&request, out, sizeof(out), &size, NULL) == ESP_ERR_INVALID_SIZE && !size);
    request.payload_size = 0;
    assert(handler(&request, out, 19, &size, NULL) == ESP_ERR_INVALID_SIZE && !size);
    assert(!status_calls);
    for (size_t i = 0; i < sizeof(out); ++i) assert(out[i] == 0xa5);
    puts("PASS request shape, health method rejection and capacity");

    uint8_t expected[20] = {1, 0, 0, 0, 0x10, 0x32, 0x54, 0x76, 0x98, 0xba, 0xdc, 0xfe};
    assert(handler(&request, out, sizeof(out), &size, NULL) == ESP_OK && size == sizeof(expected));
    assert(memcmp(out, expected, size) == 0 && out[20] == 0xa5);
    assert(startup_check == LOOM462_PENDING && !startup_observed_ms);
    puts("PASS pending snapshot and exact little-endian Iris Boot ID");

    startup_check = LOOM462_FAILED;
    expected[1] = 2;
    assert(handler(&request, out, sizeof(out), &size, NULL) == ESP_OK && size == sizeof(expected));
    assert(memcmp(out, expected, size) == 0 && startup_check == LOOM462_FAILED);
    puts("PASS failed snapshot stays failed and carries no timestamp");

    startup_check = LOOM462_OBSERVED;
    startup_observed_ms = 750;
    expected[1] = 1;
    expected[12] = 0xee;
    expected[13] = 2;
    for (unsigned i = 0; i < 2; ++i) {
        assert(handler(&request, out, sizeof(out), &size, NULL) == ESP_OK && size == sizeof(expected));
        assert(memcmp(out, expected, size) == 0 && out[20] == 0xa5);
        assert(startup_check == LOOM462_OBSERVED && startup_observed_ms == 750 && owner_lock == 0);
    }
    puts("PASS repeatable positive snapshot, no writes to the witness");

    status_error = ESP_FAIL;
    assert(handler(&request, out, sizeof(out), &size, NULL) == ESP_FAIL && !size);
    status_error = ESP_OK;
    iris.started = false;
    assert(handler(&request, out, sizeof(out), &size, NULL) == ESP_ERR_INVALID_STATE && !size);
    iris.started = true;
    iris.boot_id = 0;
    assert(handler(&request, out, sizeof(out), &size, NULL) == ESP_ERR_INVALID_STATE && !size);
    iris.boot_id = 1;
    startup_observed_ms = 0;
    assert(handler(&request, out, sizeof(out), &size, NULL) == ESP_ERR_INVALID_STATE && !size);
    startup_observed_ms = 1000;
    assert(handler(&request, out, sizeof(out), &size, NULL) == ESP_ERR_INVALID_STATE && !size);
    startup_check = LOOM462_PENDING;
    assert(handler(&request, out, sizeof(out), &size, NULL) == ESP_ERR_INVALID_STATE && !size);
    assert(memcmp(out, expected, sizeof(expected)) == 0);
    puts("PASS unavailable Iris and inconsistent witness fail closed");
    return 0;
}
