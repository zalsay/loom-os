#pragma once
#include "loom_diag_lvgl.h"

/* Checked under the existing adapter lock. Boot and Home use distinct
 * ledgers. Only the current trial receives LVGL refresh events. */
esp_err_t loom_diag_boot_receipt_locked(lv_display_t *, lv_obj_t *, loom_diag_status_t *);
esp_err_t loom_diag_home_arm_locked(lv_display_t *, lv_obj_t *, int64_t deadline_us);
void loom_diag_home_abandon_locked(lv_display_t *, lv_obj_t *);
esp_err_t loom_diag_home_poll(lv_display_t *, loom_diag_status_t *);
