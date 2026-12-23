/* main.c, after the existing USB control codec. RAM lifetime is one boot.
 * Don't read Boot ID before Iris starts: get it from the active USB session. */
#include "loom_launcher_trace.h"
enum { LOOM_TRACE_SELECTOR = 3, LOOM_TRACE_BYTES = 36 };
_Static_assert(LOOM_TRACE_SELECTOR != (int)LOOM_DIAG_DETAIL_SELECTOR, "selector collision");
_Static_assert(LOOM_RPC_DIAGNOSTIC_STATUS + 3 <= CONFIG_ESP_IRIS_MAX_RPC_HANDLERS,
               "reserve the three official recovery RPC handlers");
static portMUX_TYPE trace_lock = portMUX_INITIALIZER_UNLOCKED;
static loom_trace_t boot_trace = {.type = -1};

static void trace_put(uint8_t *p, uint64_t value, unsigned bytes)
{
    for (unsigned i = 0; i < bytes; ++i) p[i] = (uint8_t)(value >> (i * 8u));
}

void loom_trace_record(uint64_t job, loom_trace_t sample)
{
    if (job != 1) return;
    portENTER_CRITICAL(&trace_lock);
    /* The first terminal sample wins, including when cleanup fails later. */
    if (boot_trace.stage == TRACE_IDLE || boot_trace.stage == TRACE_VM ||
            boot_trace.stage == TRACE_DISPLAY || boot_trace.stage == TRACE_BIND ||
            boot_trace.stage == TRACE_SETUP || boot_trace.stage == TRACE_FRAME ||
            boot_trace.stage == TRACE_ADMITTED)
        boot_trace = sample;
    portEXIT_CRITICAL(&trace_lock);
}

static bool loom_trace_query(const esp_iris_rpc_request_t *r)
{
    return r && r->service_id == LOOM_IRIS_SERVICE && r->method_id == LOOM_RPC_DIAGNOSTIC_STATUS &&
           r->payload_size == 1 && r->payload && r->payload[0] == LOOM_TRACE_SELECTOR;
}

static esp_err_t loom_trace_rpc(const esp_iris_rpc_request_t *r, uint8_t *out,
                                size_t capacity, size_t *size, void *ctx)
{
    (void)ctx;
    if (!size) return ESP_ERR_INVALID_ARG;
    *size = 0;
    if (!out || !loom_trace_query(r)) return ESP_ERR_INVALID_ARG;
    if (capacity < LOOM_TRACE_BYTES) return ESP_ERR_INVALID_SIZE;
    esp_iris_status_t iris;
    if (esp_iris_get_status(&iris) != ESP_OK || !iris.started || !iris.session_ready ||
        !iris.boot_id || !iris.session_id || iris.transport != ESP_IRIS_TRANSPORT_KIND_USB)
        return ESP_ERR_INVALID_STATE;
    portENTER_CRITICAL(&trace_lock);
    const loom_trace_t t = boot_trace;
    portEXIT_CRITICAL(&trace_lock);
    out[0] = 1;
    out[1] = (uint8_t)t.stage;
    out[2] = out[3] = 0;
    trace_put(out + 4, iris.boot_id, 8);
    trace_put(out + 12, (uint32_t)t.native, 4);
    trace_put(out + 16, (uint32_t)t.lua_status, 4);
    trace_put(out + 20, (uint32_t)t.top, 4);
    trace_put(out + 24, (uint32_t)t.type, 4);
    trace_put(out + 28, t.module, 4);
    trace_put(out + 32, t.line, 4);
    *size = LOOM_TRACE_BYTES;
    return ESP_OK;
}
