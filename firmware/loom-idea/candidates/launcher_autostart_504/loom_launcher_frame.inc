/* Included by the LVGL adapter. This third ledger is neither boot nor exit. */
esp_err_t loom_diag_launcher_arm_locked(lv_display_t *display, lv_obj_t *screen,
                                       int64_t deadline_us)
{
    if (!display || !screen || loom_trial_active != &loom_boot_trial ||
            !loom_boot_sealed || loom_boot_trial.display != display ||
            !loom_diag_has_receipt(&loom_boot_trial.status) ||
            !loom_diag_lease(lvgl_present_find_node(display)) ||
            screen == loom_boot_trial.screen ||
            lv_display_get_screen_active(display) != screen)
        return ESP_ERR_INVALID_STATE;

    loom_trial_active = &loom_launcher_trial;
    esp_err_t error = loom_trial_arm_locked(display, screen, deadline_us);
    if (error != ESP_OK) {
        loom_trial_active = &loom_boot_trial;
        return error;
    }
    loom_launcher_trial.minimum_ticket = loom_boot_trial.status.ticket;
    /* Widgets are built, active, and locked here. Earlier partial frames
     * have no way to furnish a receipt for this newly armed ledger. */
    if (lv_obj_invalidate(screen) != LV_RESULT_OK) {
        loom_diag_frame_failed(LOOM_DIAG_FAILED, LOOM_PHASE_FRAME_ARM, LOOM_REASON_STATE, 0);
        return ESP_ERR_INVALID_STATE;
    }
    return ESP_OK;
}

void loom_diag_launcher_retire_locked(lv_display_t *display)
{
    if (loom_trial_active != &loom_launcher_trial || loom_launcher_trial.display != display)
        return;
    loom_trial_abandon_locked(display, loom_launcher_trial.screen);
    loom_launcher_trial.screen = NULL;
    loom_trial_active = &loom_boot_trial;
}

esp_err_t loom_diag_launcher_poll(lv_display_t *display, loom_diag_status_t *out)
{
    return loom_trial_poll(&loom_launcher_trial, display, out);
}
