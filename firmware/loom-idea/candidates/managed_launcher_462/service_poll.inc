/* Included after the existing handoff/presenter guard in display_service.c. */
#include "startup_check.h"
#include "freertos/task.h"

typedef struct {
    loom418_owner_t owner;
    const void *task;
    uint64_t now_ms;
} loom462_poll_t;

static uint32_t loom462_guarded_poll(void *ctx, bool healthy)
{
    const loom462_poll_t *poll = ctx;
    if (!healthy) {
        loom432_lease_end(poll->owner.session, poll->owner.generation);
        return 0;
    }
    return loom462_owner_poll(poll->owner, poll->task, poll->now_ms);
}

bool loom462_service_poll(const void *vm, const void *identity, const void *display,
                          const void *root)
{
    const struct display_service_session_t *session = &s_display.sessions[0];
    if (identity != session || !vm || !display || !root || !s_display.present_handoff_mutex ||
            xSemaphoreTake(s_display.present_handoff_mutex, 0) != pdTRUE)
        return false;

    bool observed = false;
    const uint32_t generation = session->producer_generation;
    if (loom438_watch.session == session && loom438_watch.generation == generation &&
            loom438_lease_matches(session, display, generation)) {
        const int64_t now = esp_timer_get_time();
        if (now >= loom438_watch.armed_at && now - loom438_watch.armed_at < LOOM438_TRIAL_US) {
            loom462_poll_t poll = {
                .owner = {vm, session, display, root, session->lvgl_touch_indev, generation},
                .task = xTaskGetCurrentTaskHandle(), .now_ms = (uint64_t)now / 1000u,
            };
            observed = loom438_presenter_commit(s_display.presenter, loom462_guarded_poll, &poll) != 0;
        } else {
            loom432_lease_end(session, generation);
        }
    }
    xSemaphoreGive(s_display.present_handoff_mutex);
    return observed;
}
