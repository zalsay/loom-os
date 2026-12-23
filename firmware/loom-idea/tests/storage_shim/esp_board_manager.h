#pragma once

#include "esp_err.h"

esp_err_t esp_board_manager_get_device_handle(const char *name,
                                              void **device_handle);
