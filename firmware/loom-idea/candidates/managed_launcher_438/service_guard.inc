/* Included in display_service.c. A single monitor is owned by the one
 * managed trial per boot; all monitor fields are protected by handoff. */
#include "guard.h"
#include "esp_timer.h"

enum { LOOM438_MONITOR_US = 10000, LOOM438_TRIAL_US = 120000000 };

static struct {
    esp_timer_handle_t timer;
    const struct display_service_session_t *session;
    uint32_t generation;
    int64_t armed_at;
} loom438_watch;

static bool loom438_lease_matches(const struct display_service_session_t *session,
                                  const void *display, uint32_t generation)
{
    const display_present_lease_t *lease = &s_display.present_lease;
    return generation && session->active && !session->closing &&
           session->mode == DISPLAY_SERVICE_MODE_EXCLUSIVE_LVGL &&
           session->lvgl_display == display && session->producer_generation == generation &&
           lease->state == DISPLAY_PRESENT_LEASE_ACTIVE &&
           lease->active_producer == session && lease->generation == generation;
}

typedef struct {
    loom418_owner_t owner;
    const void *source;
    uint64_t now_ms;
    enum { LOOM438_POLL, LOOM438_ARM, LOOM438_TOUCH } op;
} loom438_request_t;

static uint32_t loom438_owner_commit(void *arg, bool healthy)
{
    const loom438_request_t *req = arg;
    if (!healthy) {
        loom432_lease_end(req->owner.session, req->owner.generation);
        return 0;
    }
    if (req->op == LOOM438_ARM) return loom432_render(req->owner, req->now_ms);
    if (req->op == LOOM438_TOUCH) return loom432_click(req->owner, req->source);
    return loom432_status() == LOOM431_OPEN;
}

static void loom438_monitor(void *unused)
{
    (void)unused;
    if (xSemaphoreTake(s_display.present_handoff_mutex, 0) != pdTRUE) return;
    const struct display_service_session_t *session = loom438_watch.session;
    if (session) {
        const uint32_t generation = loom438_watch.generation;
        const int64_t now = esp_timer_get_time();
        loom438_request_t req = {.owner = {.session = session, .generation = generation},
                                 .op = LOOM438_POLL};
        const bool live = now >= loom438_watch.armed_at &&
            now - loom438_watch.armed_at < LOOM438_TRIAL_US &&
            loom438_lease_matches(session, session->lvgl_display, generation);
        if (!live) (void)loom438_owner_commit(&req, false);
        if (!live || !loom438_presenter_commit(s_display.presenter, loom438_owner_commit, &req)) {
            loom438_watch.session = NULL;
            (void)esp_timer_stop(loom438_watch.timer);
        }
    }
    xSemaphoreGive(s_display.present_handoff_mutex);
}

bool loom432_service_renderable(const void *vm, const void *identity,
                                 const void *display, const void *root)
{
    struct display_service_session_t *session = &s_display.sessions[0];
    if (identity != session || !vm || !display || !root || !s_display.present_handoff_mutex ||
            xSemaphoreTake(s_display.present_handoff_mutex, 0) != pdTRUE) return false;
    const uint32_t generation = session->producer_generation;
    const int64_t now = esp_timer_get_time();
    bool ok = false;
    if (!loom438_watch.session && now >= 0 && loom438_lease_matches(session, display, generation)) {
        if (!loom438_watch.timer) {
            const esp_timer_create_args_t cfg = {
                .callback = loom438_monitor, .dispatch_method = ESP_TIMER_TASK,
                .name = "loom438_health", .skip_unhandled_events = true,
            };
            esp_timer_handle_t timer = NULL;
            if (esp_timer_create(&cfg, &timer) == ESP_OK) loom438_watch.timer = timer;
        }
        if (loom438_watch.timer &&
                esp_timer_start_periodic(loom438_watch.timer, LOOM438_MONITOR_US) == ESP_OK) {
            loom438_request_t req = {
                .owner = {vm, session, display, root, session->lvgl_touch_indev, generation},
                .now_ms = (uint64_t)now / 1000u, .op = LOOM438_ARM,
            };
            ok = loom438_presenter_commit(s_display.presenter, loom438_owner_commit, &req) != 0;
            if (ok) {
                loom438_watch.session = session;
                loom438_watch.generation = generation;
                loom438_watch.armed_at = now;
            } else {
                (void)esp_timer_stop(loom438_watch.timer);
            }
        }
    }
    xSemaphoreGive(s_display.present_handoff_mutex);
    return ok;
}

uint32_t loom438_service_touch(const void *vm, const void *identity,
                               const void *display, const void *root, const void *source)
{
    struct display_service_session_t *session = &s_display.sessions[0];
    if (identity != session || !vm || !display || !root || !source || !s_display.present_handoff_mutex ||
            xSemaphoreTake(s_display.present_handoff_mutex, 0) != pdTRUE) return 0;
    uint32_t ticket = 0;
    const uint32_t generation = session->producer_generation;
    if (loom438_watch.session == session && loom438_watch.generation == generation &&
            loom438_lease_matches(session, display, generation) && session->lvgl_touch_indev == source) {
        const int64_t now = esp_timer_get_time();
        loom438_request_t req = {.owner = {vm, session, display, root, source, generation},
                                 .source = source, .op = LOOM438_TOUCH};
        if (now >= loom438_watch.armed_at && now - loom438_watch.armed_at < LOOM438_TRIAL_US) {
            ticket = loom438_presenter_commit(s_display.presenter, loom438_owner_commit, &req);
        } else {
            (void)loom438_owner_commit(&req, false);
        }
    }
    xSemaphoreGive(s_display.present_handoff_mutex);
    return ticket;
}
