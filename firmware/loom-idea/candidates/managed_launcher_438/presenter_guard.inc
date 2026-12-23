/* Append to the private presenter translation unit. The task holds the
 * display handoff mutex. Lock order: lifecycle -> tracker -> owner. The
 * tracker is the same one updated by the real TE ISR; the ISR never takes
 * the lifecycle or owner lock and does not call this function. */
#include "guard.h"

uint32_t loom438_presenter_commit(esp_display_presenter_t *presenter,
                                  loom438_commit_t commit, void *ctx)
{
    if (!presenter) return commit(ctx, false);
    portENTER_CRITICAL(&presenter->lifecycle_lock);
    esp_display_present_frame_tracker_t *tracker =
        presenter->state == ESP_DISPLAY_PRESENTER_STATE_OPEN ? presenter->tracker : NULL;
    uint32_t result;
    if (!tracker) {
        result = commit(ctx, false);
    } else {
        portENTER_CRITICAL(&tracker->lock);
        result = commit(ctx, tracker->frame.initialized && !tracker->frame.faulted);
        portEXIT_CRITICAL(&tracker->lock);
    }
    portEXIT_CRITICAL(&presenter->lifecycle_lock);
    return result;
}
