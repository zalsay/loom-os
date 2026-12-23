#pragma once
/* Host-only error constants consumed by the frozen pure lease code. */
typedef int esp_err_t;
enum {
    ESP_OK = 0, ESP_ERR_INVALID_ARG = 0x102, ESP_ERR_INVALID_STATE = 0x103,
    ESP_ERR_NOT_SUPPORTED = 0x106, ESP_ERR_TIMEOUT = 0x107,
};
