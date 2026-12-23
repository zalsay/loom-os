/* Compiled in main.c after the standard Iris and FreeRTOS headers. */
#include "loom_launcher_control.h"
#include <stdint.h>
#include <string.h>

static portMUX_TYPE loom506_lock = portMUX_INITIALIZER_UNLOCKED;
static struct {
    uint32_t ticket;
    uint32_t revision;
    uint64_t queued_at;
    uint32_t queued_revision;
    uint32_t queued_session;
    uint8_t action, outcome, view;
} loom506;

static enum loom506_view loom506_source(unsigned action)
{
    if (action == LOOM506_OPEN_DEMO || action == LOOM506_EXIT) return LOOM506_LAUNCHER;
    if (action == LOOM506_BACK) return LOOM506_DEMO;
    return LOOM506_OFF;
}

static enum loom506_view loom506_target(unsigned action)
{
    if (action == LOOM506_OPEN_DEMO) return LOOM506_DEMO;
    if (action == LOOM506_BACK) return LOOM506_LAUNCHER;
    if (action == LOOM506_EXIT) return LOOM506_CLOSING;
    return LOOM506_OFF;
}

static bool loom506_active(void)
{
    return loom506.outcome == LOOM506_QUEUED || loom506.outcome == LOOM506_RUNNING;
}

static void loom506_set_view(enum loom506_view view)
{
    if (loom506.view != view) {
        loom506.view = view;
        if (loom506.revision < UINT32_MAX) loom506.revision++;
    }
}

void loom506_publish(enum loom506_view view)
{
    portENTER_CRITICAL(&loom506_lock);
    loom506_set_view(view);
    if (loom506.outcome == LOOM506_RUNNING) {
        if (view != loom506_target(loom506.action)) loom506.outcome = LOOM506_ACTION_FAILED;
        else if (view != LOOM506_CLOSING) loom506.outcome = LOOM506_APPLIED;
    }
    portEXIT_CRITICAL(&loom506_lock);
}

void loom506_finish(bool home_presented)
{
    portENTER_CRITICAL(&loom506_lock);
    if (loom506_active()) {
        loom506.outcome = home_presented && loom506.outcome == LOOM506_RUNNING &&
            loom506.action == LOOM506_EXIT && loom506.view == LOOM506_CLOSING
            ? LOOM506_APPLIED : LOOM506_ACTION_FAILED;
    }
    loom506_set_view(home_presented ? LOOM506_IDEA_HOME : LOOM506_FAILED);
    portEXIT_CRITICAL(&loom506_lock);
}

unsigned loom506_take(void)
{
    unsigned action = 0;
    portENTER_CRITICAL(&loom506_lock);
    const bool queued = loom506.outcome == LOOM506_QUEUED;
    portEXIT_CRITICAL(&loom506_lock);
    if (!queued) return 0;
    esp_iris_status_t iris;
    const bool connected = esp_iris_get_status(&iris) == ESP_OK && iris.started &&
        iris.session_ready && iris.session_id && iris.transport == ESP_IRIS_TRANSPORT_KIND_USB;
    const uint64_t now = (uint64_t)esp_timer_get_time();
    portENTER_CRITICAL(&loom506_lock);
    if (loom506.outcome == LOOM506_QUEUED) {
        if (now < loom506.queued_at) {
            /* An Iris enqueue raced with this clock sample. Try next tick. */
        } else if (!connected || iris.session_id != loom506.queued_session ||
                   now - loom506.queued_at >= LOOM506_TTL_US) {
            loom506.outcome = LOOM506_EXPIRED;
        } else if (loom506.revision != loom506.queued_revision ||
                   loom506.view != loom506_source(loom506.action)) {
            loom506.outcome = LOOM506_VIEW_CHANGED;
        } else {
            action = loom506.action;
            loom506.outcome = LOOM506_RUNNING;
        }
    }
    portEXIT_CRITICAL(&loom506_lock);
    return action;
}

static uint64_t loom506_read(const uint8_t *p, unsigned n)
{
    uint64_t value = 0;
    for (unsigned i = 0; i < n; ++i) value |= (uint64_t)p[i] << (8u * i);
    return value;
}

static void loom506_write(uint8_t *p, uint64_t value, unsigned n)
{
    for (unsigned i = 0; i < n; ++i) p[i] = (uint8_t)(value >> (8u * i));
}

static esp_err_t loom506_rpc(const esp_iris_rpc_request_t *request, uint8_t *out,
    size_t capacity, size_t *size)
{
    if (!size) return ESP_ERR_INVALID_ARG;
    *size = 0;
    if (!request || !out || request->service_id != LOOM_IRIS_SERVICE ||
        request->method_id != LOOM_RPC_STATUS)
        return ESP_ERR_INVALID_ARG;
    if (capacity < LOOM506_REPLY_BYTES ||
        (request->payload_size != LOOM506_QUERY_BYTES && request->payload_size != LOOM506_STATUS_BYTES))
        return ESP_ERR_INVALID_SIZE;
    const bool submit = request->payload_size == LOOM506_QUERY_BYTES;
    const uint8_t *p = request->payload;
    if (!p || p[0] != LOOM506_SCHEMA || (submit &&
        (loom506_source(p[1]) == LOOM506_OFF || p[2] || p[3]))) return ESP_ERR_INVALID_ARG;

    esp_iris_status_t iris;
    if (esp_iris_get_status(&iris) != ESP_OK || !iris.started || !iris.session_ready ||
        !iris.boot_id || !iris.session_id || iris.transport != ESP_IRIS_TRANSPORT_KIND_USB)
        return ESP_ERR_INVALID_STATE;
    const uint64_t now = (uint64_t)esp_timer_get_time();
    const uint32_t revision = submit ? (uint32_t)loom506_read(p + 12, 4) : 0;
    if (submit && loom506_read(p + 4, 8) != iris.boot_id) return ESP_ERR_INVALID_STATE;

    portENTER_CRITICAL(&loom506_lock);
    if (submit && (loom506_active() || loom506.ticket == UINT32_MAX ||
                   loom506.revision == UINT32_MAX || revision != loom506.revision ||
                   loom506.view != loom506_source(p[1]))) {
        portEXIT_CRITICAL(&loom506_lock);
        return ESP_ERR_INVALID_STATE;
    }
    if (submit) {
        loom506.ticket++;
        loom506.action = p[1];
        loom506.outcome = LOOM506_QUEUED;
        loom506.queued_session = iris.session_id;
        loom506.queued_at = now;
        /* Consume this admission revision even if the action later expires. */
        loom506.revision++;
        loom506.queued_revision = loom506.revision;
    }
    memset(out, 0, LOOM506_REPLY_BYTES);
    out[0] = LOOM506_SCHEMA;
    out[1] = loom506.view;
    out[2] = loom506.outcome;
    out[3] = loom506.action;
    loom506_write(out + 4, iris.boot_id, 8);
    loom506_write(out + 12, loom506.revision, 4);
    loom506_write(out + 16, loom506.ticket, 4);
    portEXIT_CRITICAL(&loom506_lock);
    *size = LOOM506_REPLY_BYTES;
    return ESP_OK;
}
