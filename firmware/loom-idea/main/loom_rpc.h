#pragma once
#include "esp_iris.h"
#include "loom_control.h"

#define LOOM_IRIS_SERVICE 0x4c4f
enum { LOOM_RPC_STATUS = 1, LOOM_RPC_START = 2,
       LOOM_RPC_TEST = 3, LOOM_RPC_RESULT = 4 };
/* Caller holds the control lock. Responds with an application result byte.
 * Never waits for Lua, UI, filesystem, or a test result. */
esp_err_t loom_rpc_dispatch(loom_control_t *control,
    const esp_iris_rpc_request_t *request, uint64_t now_ms,
    uint8_t *response, size_t capacity, size_t *size);
