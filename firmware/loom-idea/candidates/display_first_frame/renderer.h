#pragma once
#include "../display_baseline/bootstrap.h"

/* 383 start_and_wait callback for a single serialized owner/render task.
 * Does not dispatch a worker, retain handles, service touch, or supply
 * handoff/teardown callbacks. A failed frame must not be retried. */
esp_err_t loom_render_start_frame(void *ctx, const loom_baseline_binding_t *binding,
    esp_lcd_touch_handle_t touch, uint32_t budget_ms, loom_first_frame_t *out);
