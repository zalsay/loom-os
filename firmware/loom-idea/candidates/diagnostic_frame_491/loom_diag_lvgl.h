#pragma once

#include "esp_err.h"
#include "loom_diag_contract.h"
#include "lvgl.h"

/* Same LVGL lock as screen load. Once per boot in this diagnostic profile. */
esp_err_t loom_diag_arm_locked(lv_display_t *display, lv_obj_t *screen,
                              int64_t deadline_us);
void loom_diag_abandon_locked(lv_display_t *display, lv_obj_t *screen);
/* Nonblocking acquisition of the LVGL lock. No access from an RPC worker. */
esp_err_t loom_diag_poll(lv_display_t *display, loom_diag_status_t *out);
