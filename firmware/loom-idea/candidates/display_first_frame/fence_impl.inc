/* Shared with the host fault fixture; requires presenter-private definitions. */
#include "fence.h"

static bool supports_exact_te(const esp_display_presenter_t *p)
{
    return p->config.target.fb.mode == ESP_DISPLAY_PRESENT_MODE_TE_SYNC &&
           p->endpoint_ops && strcmp(p->endpoint_ops->name, "te_compose") == 0 &&
           p->endpoint_ops->quiesce_present_tail == 0 && p->tracker &&
           esp_display_present_tracker_tracks_transfer(p->tracker);
}

esp_err_t loom_presenter_require_te(esp_display_presenter_t *p)
{
    if (!p) return ESP_ERR_INVALID_ARG;
    esp_err_t err = presenter_enter(p, false);
    if (err != ESP_OK) return err;
    err = supports_exact_te(p) ? ESP_OK : ESP_ERR_NOT_SUPPORTED;
    presenter_leave(p);
    return err;
}

esp_err_t loom_presenter_commit_exact(esp_display_presenter_t *p,
    const esp_display_presenter_submit_t *submit, uint32_t budget_ms,
    uint64_t *completed_ticket)
{
    if (!completed_ticket) return ESP_ERR_INVALID_ARG;
    *completed_ticket = 0;
    if (!p || !submit || submit->coverage != ESP_DISPLAY_PRESENT_COVERAGE_FULL ||
        submit->areas || submit->area_count || !budget_ms || budget_ms > 10000)
        return ESP_ERR_INVALID_ARG;

    /* Producer calls are serialized by the resident task. The active ticket
     * resets inside commit; sample it before committing. No other submitter
     * may race these observations; IRQs may advance completion only. */
    esp_err_t err = presenter_enter(p, false);
    if (err != ESP_OK) return err;
    if (!supports_exact_te(p) || !p->frame.active || p->frame.region_held ||
        esp_display_present_tracker_get_producer_task(p->tracker) != xTaskGetCurrentTaskHandle()) {
        presenter_leave(p);
        return ESP_ERR_INVALID_STATE;
    }
    const uint64_t ticket = p->frame.id;
    const uint64_t before = p->endpoint_ops->last_submitted(p->mode_ctx);
    if (ticket <= before) {
        presenter_leave(p);
        return ESP_ERR_INVALID_STATE;
    }
    /* Keep the outer lifecycle reference while commit and fence reads run. */
    const TickType_t start = xTaskGetTickCount();
    TickType_t limit = pdMS_TO_TICKS(budget_ms);
    if (!limit) limit = 1;
    err = esp_display_presenter_commit_frame(p, submit);
    while (err == ESP_OK) {
        const uint64_t submitted = p->endpoint_ops->last_submitted(p->mode_ctx);
        const uint64_t transfer = p->endpoint_ops->completed_transfer(p->mode_ctx);
        const uint64_t present = p->endpoint_ops->completed_present(p->mode_ctx);
        const TickType_t elapsed = xTaskGetTickCount() - start;
        if (elapsed >= limit) {
            err = ESP_ERR_TIMEOUT;
        } else if (submitted != ticket || transfer > ticket || present > ticket) {
            err = ESP_ERR_INVALID_STATE;
        } else if (loom_exact_frame(ticket, before, submitted, transfer, present)) {
            break;
        } else {
            (void)esp_display_present_tracker_wait_completion(p->tracker, limit - elapsed);
        }
    }
    presenter_leave(p);
    if (err == ESP_OK) *completed_ticket = ticket;
    return err;
}
