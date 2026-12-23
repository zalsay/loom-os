/* One boot-time trial, serialized by the existing LVGL mutex, not the IRQ. */
#include "loom_diag_lvgl.h"
#include "loom_diag_present.h"
#include "esp_lv_adapter.h"

static struct {
    lv_display_t *display;
    lv_obj_t *screen;
    loom_diag_status_t status;
    loom_diag_raster_t raster;
    int64_t deadline_us;
    bool tracking;
} loom_diag_trial;

static void loom_diag_frame_failed(uint8_t state, uint8_t phase, uint8_t reason,
                                  int32_t error)
{
    loom_diag_note(&loom_diag_trial.status.failure, phase, reason, error);
    loom_diag_trial.status.state = state;
    loom_diag_trial.status.ticket = 0;
    loom_diag_trial.tracking = false;
}

static bool loom_diag_lease(const esp_lv_adapter_display_node_t *node)
{
    return node && node->lv_disp == loom_diag_trial.display &&
           node->cfg.producer_generation == loom_diag_trial.status.generation &&
           node->cfg.validate_generation &&
           node->cfg.validate_generation(node->cfg.validation_user_ctx,
                                         loom_diag_trial.status.generation);
}

static bool loom_diag_current(const esp_lv_adapter_display_node_t *node)
{
    if (loom_diag_lease(node) && !node->fault) {
        esp_display_present_fault_reason_t fault;
        esp_err_t error = esp_display_presenter_get_fault_reason(node->cfg.presenter, &fault);
        loom_diag_note_esp(&loom_diag_trial.status.failure, LOOM_PHASE_FRAME_OWNER, error);
        if (error == ESP_OK && fault == ESP_DISPLAY_PRESENT_FAULT_NONE &&
                lv_display_get_screen_active(node->lv_disp) == loom_diag_trial.screen)
            return true;
    }
    loom_diag_note(&loom_diag_trial.status.failure, LOOM_PHASE_FRAME_OWNER, LOOM_REASON_STATE, 0);
    return false;
}

esp_err_t loom_diag_arm_locked(lv_display_t *display, lv_obj_t *screen,
                              int64_t deadline_us)
{
    const int64_t now = esp_timer_get_time();
    if (!display || !screen || loom_diag_trial.status.state || now < 0 ||
            deadline_us <= now || deadline_us - now > INT64_C(8000000))
        return ESP_ERR_INVALID_STATE;
    esp_lv_adapter_display_node_t *node = lvgl_present_find_node(display);
    if (!node || node->fault || node->frame_active ||
            node->caps.contract != ESP_DISPLAY_PRESENT_CONTRACT_PARTITION ||
            node->caps.width != 480 || node->caps.height != 480 ||
            !node->cfg.producer_generation || !node->cfg.validate_generation ||
            !node->cfg.validate_generation(node->cfg.validation_user_ctx,
                                           node->cfg.producer_generation))
        return ESP_ERR_INVALID_STATE;
    loom_diag_trial.display = display;
    loom_diag_trial.screen = screen;
    loom_diag_trial.deadline_us = deadline_us;
    loom_diag_trial.status = (loom_diag_status_t){
        .state = LOOM_DIAG_PENDING, .generation = node->cfg.producer_generation,
    };
    return ESP_OK;
}

void loom_diag_abandon_locked(lv_display_t *display, lv_obj_t *screen)
{
    if (loom_diag_trial.status.state == LOOM_DIAG_PENDING &&
            loom_diag_trial.display == display && loom_diag_trial.screen == screen) {
        loom_diag_frame_failed(LOOM_DIAG_FAILED, LOOM_PHASE_SCREEN_LOAD, LOOM_REASON_STATE, 0);
        loom_diag_trial.screen = NULL;
    }
}

static void loom_diag_begin(esp_lv_adapter_display_node_t *node)
{
    if (loom_diag_trial.status.state != LOOM_DIAG_PENDING ||
            node->lv_disp != loom_diag_trial.display)
        return;
    if (!loom_diag_lease(node) || node->fault) {
        loom_diag_frame_failed(LOOM_DIAG_FAILED, LOOM_PHASE_FRAME_OWNER, LOOM_REASON_STATE, 0);
    } else if (lv_display_get_screen_active(node->lv_disp) == loom_diag_trial.screen) {
        if (!loom_diag_current(node)) {
            loom_diag_frame_failed(LOOM_DIAG_FAILED, LOOM_PHASE_FRAME_OWNER, LOOM_REASON_STATE, 0);
            return;
        }
        loom_diag_trial.tracking = true;
        loom_diag_trial.raster = (loom_diag_raster_t){
            .width = node->caps.width, .height = node->caps.height,
        };
    }
}

static bool loom_diag_tracking(const esp_lv_adapter_display_node_t *node)
{
    return loom_diag_trial.tracking && node->lv_disp == loom_diag_trial.display;
}

static void loom_diag_cancel(esp_lv_adapter_display_node_t *node, uint8_t phase, esp_err_t error)
{
    if (loom_diag_tracking(node))
        loom_diag_frame_failed(LOOM_DIAG_FAILED, phase,
                               error == ESP_OK ? LOOM_REASON_RASTER : LOOM_REASON_ESP_ERROR,
                               error);
}

static void loom_diag_region(esp_lv_adapter_display_node_t *node,
                             const lvgl_present_area_t *area)
{
    if (loom_diag_tracking(node)) {
        loom_diag_accept_tile(&loom_diag_trial.raster, area->x1, area->y1,
                             area->x2, area->y2);
        if (loom_diag_trial.raster.rejected)
            loom_diag_note(&loom_diag_trial.status.failure, LOOM_PHASE_FRAME_RASTER,
                           LOOM_REASON_RASTER, 0);
    }
}

/* Ordinary frames and diagnostic frames without a full raster still take
 * the stock commit path; that path cannot supply a diagnostic receipt. */
static bool loom_diag_commit(esp_lv_adapter_display_node_t *node, esp_err_t *result)
{
    if (!loom_diag_tracking(node)) return false;
    if (!loom_diag_current(node)) {
        loom_diag_frame_failed(LOOM_DIAG_FAILED, LOOM_PHASE_FRAME_OWNER, LOOM_REASON_STATE, 0);
        return false;
    }
    if (!loom_diag_full(&loom_diag_trial.raster)) {
        loom_diag_cancel(node, LOOM_PHASE_FRAME_RASTER, ESP_OK);
        return false;
    }
    const int64_t now = esp_timer_get_time();
    if (now < 0 || now >= loom_diag_trial.deadline_us ||
            loom_diag_trial.deadline_us - now < 1000) {
        loom_diag_frame_failed(LOOM_DIAG_TIMEOUT, LOOM_PHASE_FRAME_COMMIT,
                               now < 0 ? LOOM_REASON_CLOCK : LOOM_REASON_DEADLINE, 0);
        return false;
    }
    const uint32_t left_ms = (uint32_t)((loom_diag_trial.deadline_us - now) / 1000);
    uint64_t ticket = 0;
    *result = loom_diag_present_commit_exact(node->cfg.presenter,
        left_ms <= 1000 ? left_ms : 1000, &ticket);
    loom_diag_note_esp(&loom_diag_trial.status.failure, LOOM_PHASE_FRAME_COMMIT, *result);
    const int64_t end = esp_timer_get_time();
    if (*result == ESP_ERR_TIMEOUT || end >= loom_diag_trial.deadline_us) {
        loom_diag_frame_failed(LOOM_DIAG_TIMEOUT, LOOM_PHASE_FRAME_COMMIT, LOOM_REASON_DEADLINE, 0);
    } else if (*result != ESP_OK || !ticket || end < now || !loom_diag_current(node)) {
        loom_diag_frame_failed(LOOM_DIAG_FAILED, LOOM_PHASE_FRAME_COMMIT,
                               end < now ? LOOM_REASON_CLOCK : LOOM_REASON_RECEIPT, 0);
    } else {
        loom_diag_trial.tracking = false;
        loom_diag_trial.status.state = LOOM_DIAG_COMPLETE;
        loom_diag_trial.status.ticket = ticket;
    }
    return true;
}

esp_err_t loom_diag_poll(lv_display_t *display, loom_diag_status_t *out)
{
    if (!display || !out) return ESP_ERR_INVALID_ARG;
    esp_err_t result = esp_lv_adapter_lock(0);
    if (result != ESP_OK) return result;
    if (display != loom_diag_trial.display || !loom_diag_trial.status.state) {
        result = ESP_ERR_INVALID_STATE;
    } else {
        esp_lv_adapter_display_node_t *node = lvgl_present_find_node(display);
        if ((loom_diag_trial.status.state == LOOM_DIAG_PENDING && !loom_diag_lease(node)) ||
                (loom_diag_trial.status.state == LOOM_DIAG_COMPLETE && !loom_diag_current(node)))
            loom_diag_frame_failed(LOOM_DIAG_FAILED, LOOM_PHASE_FRAME_OWNER, LOOM_REASON_STATE, 0);
        *out = loom_diag_trial.status;
    }
    esp_lv_adapter_unlock();
    return result;
}
