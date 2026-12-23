/* Same translation unit as the 438 handoff/watch checks. */
#include "callback_guard.h"
#include "freertos/task.h"

typedef struct {
    loom418_owner_t owner;
    const void *task;
    uint32_t ticket;
} loom441_completion_t;

static uint32_t loom441_complete_guard(void *context, bool healthy)
{
    const loom441_completion_t *request = context;
    if (!healthy) {
        loom432_lease_end(request->owner.session, request->owner.generation);
        return 0;
    }
    return loom441_owner_complete(request->owner, request->ticket, true, request->task);
}

bool loom441_service_complete(const void *vm, const void *identity,
                              const void *display, const void *root,
                              uint32_t ticket, uint32_t *generation)
{
    const struct display_service_session_t *session = &s_display.sessions[0];
    if (identity != session || !vm || !display || !root || !ticket || !generation ||
            !s_display.present_handoff_mutex ||
            xSemaphoreTake(s_display.present_handoff_mutex, 0) != pdTRUE) return false;

    bool accepted = false;
    const uint32_t current = session->producer_generation;
    if (loom438_watch.session == session && loom438_watch.generation == current &&
            loom438_lease_matches(session, display, current)) {
        const int64_t now = esp_timer_get_time();
        if (now >= loom438_watch.armed_at && now - loom438_watch.armed_at < LOOM438_TRIAL_US) {
            /* Neither task lookup nor Lua work runs under lifecycle/tracker/owner. */
            loom441_completion_t completion = {
                .owner = {vm, session, display, root, session->lvgl_touch_indev, current},
                .task = xTaskGetCurrentTaskHandle(),
                .ticket = ticket,
            };
            accepted = loom438_presenter_commit(
                s_display.presenter, loom441_complete_guard, &completion) != 0;
            if (accepted) *generation = current;
        } else {
            loom432_lease_end(session, current);
        }
    }
    xSemaphoreGive(s_display.present_handoff_mutex);
    return accepted;
}
