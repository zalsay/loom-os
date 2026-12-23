#include "loom_rpc.h"
#include <string.h>

static uint32_t read32(const uint8_t *p)
{ return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24; }
static void write32(uint8_t *p, uint32_t n)
{ for (unsigned i = 0; i < 4; ++i) p[i] = (uint8_t)(n >> (8 * i)); }

esp_err_t loom_rpc_dispatch(loom_control_t *c, const esp_iris_rpc_request_t *r,
    uint64_t now, uint8_t *out, size_t capacity, size_t *size)
{
    if (size) *size = 0;
    if (!c || !r || !out || !size || (r->payload_size && !r->payload))
        return ESP_ERR_INVALID_ARG;
    if (capacity < 20) return ESP_ERR_INVALID_SIZE;
    memset(out, 0, 20);
    out[0] = LOOM_INVALID;
    *size = 1;
    if (r->service_id != LOOM_IRIS_SERVICE) return ESP_OK;
    if (r->method_id == LOOM_RPC_STATUS && r->payload_size == 0) {
        out[0] = LOOM_OK; out[1] = 1; /* Loom protocol schema */
        out[2] = c->start_attempted; out[3] = c->submitted;
        out[4] = c->runtime_verified; out[5] = c->job.state; out[6] = c->job.result;
        write32(out + 8, c->capabilities); write32(out + 12, c->job.id);
        *size = 20;
    } else if (r->method_id == LOOM_RPC_RESULT && r->payload_size == 4) {
        uint32_t id = read32(r->payload);
        if (id && id == c->job.id) {
            out[0] = LOOM_OK; out[1] = c->job.state; out[2] = c->job.result;
            write32(out + 4, id); *size = 8;
        }
    } else if ((r->method_id == LOOM_RPC_START && r->payload_size == 0) ||
               (r->method_id == LOOM_RPC_TEST && r->payload_size == 2)) {
        uint32_t id = 0;
        uint16_t test = r->payload_size == 2 ?
            (uint16_t)((uint16_t)r->payload[0] | (uint16_t)r->payload[1] << 8) : 0;
        out[0] = (uint8_t)loom_control_submit(c, r->request_id,
            r->method_id == LOOM_RPC_START ? LOOM_OP_START : LOOM_OP_TEST,
            test, now, r->deadline_ms, &id);
        write32(out + 4, id); *size = 8;
    }
    return ESP_OK;
}
