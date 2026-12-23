/* Appended only inside the pinned presenter translation unit. */
#include "loom_diag_present.h"
#include "loom_diag_contract.h"

esp_err_t loom_diag_present_commit_exact(esp_display_presenter_t *p,
    uint32_t budget_ms, uint64_t *completed_ticket)
{
    if (!completed_ticket) return ESP_ERR_INVALID_ARG;
    *completed_ticket = 0;
    if (!p || !budget_ms || budget_ms > 1000) return ESP_ERR_INVALID_ARG;

    esp_err_t err = presenter_enter(p, false);
    if (err != ESP_OK) return err;
    const bool supported = p->config.target.fb.mode == ESP_DISPLAY_PRESENT_MODE_TE_SYNC &&
        p->endpoint_ops && strcmp(p->endpoint_ops->name, "te_compose") == 0 &&
        !p->endpoint_ops->quiesce_present_tail && p->tracker &&
        esp_display_present_tracker_tracks_transfer(p->tracker);
    if (!supported || !p->frame.active || p->frame.region_held ||
            esp_display_present_tracker_get_producer_task(p->tracker) != xTaskGetCurrentTaskHandle() ||
            esp_display_present_tracker_is_faulted(p->tracker)) {
        presenter_leave(p);
        return ESP_ERR_INVALID_STATE;
    }

    /* The resident LVGL task is the only submitter. Keep the lifecycle
     * reference while waiting; the transport completion can advance via IRQ. */
    const uint64_t ticket = p->frame.id;
    const uint64_t before = p->endpoint_ops->last_submitted(p->mode_ctx);
    const TickType_t start = xTaskGetTickCount();
    const TickType_t limit = pdMS_TO_TICKS(budget_ms);
    if (ticket <= before || !limit) {
        presenter_leave(p);
        return ticket <= before ? ESP_ERR_INVALID_STATE : ESP_ERR_TIMEOUT;
    }
    const esp_display_presenter_submit_t submit = {
        .coverage = ESP_DISPLAY_PRESENT_COVERAGE_FULL,
    };
    err = esp_display_presenter_commit_frame(p, &submit);
    while (err == ESP_OK) {
        const uint64_t published = p->endpoint_ops->last_submitted(p->mode_ctx);
        const uint64_t sent = p->endpoint_ops->completed_transfer(p->mode_ctx);
        const uint64_t shown = p->endpoint_ops->completed_present(p->mode_ctx);
        const TickType_t elapsed = xTaskGetTickCount() - start;
        if (elapsed >= limit) {
            err = ESP_ERR_TIMEOUT;
        } else if (esp_display_present_tracker_is_faulted(p->tracker) ||
                   published != ticket || sent > ticket || shown > ticket) {
            err = ESP_ERR_INVALID_STATE;
        } else if (loom_diag_ticket_done(ticket, before, published, sent, shown)) {
            *completed_ticket = ticket;
            break;
        } else {
            (void)esp_display_present_tracker_wait_completion(p->tracker, limit - elapsed);
        }
    }
    presenter_leave(p);
    return err;
}
