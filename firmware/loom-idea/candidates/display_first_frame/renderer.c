#include "renderer.h"
#include "fence.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include <string.h>

enum { WIDTH = 480, HEIGHT = 480, ROW_BYTES = WIDTH * 2 };

typedef struct { int64_t start, last, limit; } clock_budget_t;

static esp_err_t check_time(clock_budget_t *clock)
{
    const int64_t now = esp_timer_get_time();
    if (now < clock->last) return ESP_ERR_INVALID_STATE;
    clock->last = now;
    return now - clock->start >= clock->limit ? ESP_ERR_TIMEOUT : ESP_OK;
}

esp_err_t loom_render_start_frame(void *ctx, const loom_baseline_binding_t *binding,
    esp_lcd_touch_handle_t touch, uint32_t budget_ms, loom_first_frame_t *out)
{
    (void)ctx;
    (void)touch;
    if (!out) return ESP_ERR_INVALID_ARG;
    *out = (loom_first_frame_t){0};
    if (!binding || !binding->owner || !binding->producer || !binding->presenter ||
        !binding->generation || binding->owner != (uintptr_t)xTaskGetCurrentTaskHandle() ||
        !budget_ms || budget_ms > LOOM_OWNER_MAX_BUDGET_MS) return ESP_ERR_INVALID_ARG;
    const int64_t start = esp_timer_get_time();
    if (start < 0) return ESP_ERR_INVALID_STATE;
    clock_budget_t clock = { start, start, (int64_t)budget_ms * 1000 };
    esp_display_presenter_t *const p = binding->presenter;
    if (!display_service_presenter_validate(binding->producer, binding->generation))
        return ESP_ERR_INVALID_STATE;
    esp_err_t err = loom_presenter_require_te(p);
    if (err != ESP_OK) return err;

    esp_display_presenter_caps_t caps = {0};
    err = esp_display_presenter_get_caps(p, &caps);
    if (err != ESP_OK) return err;
    if (caps.contract != ESP_DISPLAY_PRESENT_CONTRACT_PARTITION ||
        caps.width != WIDTH || caps.height != HEIGHT ||
        caps.pixel_format != ESP_DISPLAY_PRESENT_PIXEL_FORMAT_RGB565 ||
        caps.drawbuf_bytes < ROW_BYTES)
        return ESP_ERR_NOT_SUPPORTED;

    if ((err = check_time(&clock)) != ESP_OK) return err;
    if ((err = esp_display_presenter_rebind_producer(p)) != ESP_OK) return err;
    if ((err = check_time(&clock)) != ESP_OK) return err;

    /* Empty damage list forces full raster in the frozen planner. */
    const esp_display_present_surface_request_t request = {0};
    size_t count = 0;
    bool full = false;
    err = esp_display_presenter_begin_next_frame(p, &request, NULL, 0, &count, &full);
    if (err != ESP_OK) return err;
    if (!full || count) {
        err = ESP_ERR_INVALID_STATE;
        goto cancel;
    }
    for (size_t y = 0; y < HEIGHT;) {
        if ((err = check_time(&clock)) != ESP_OK) goto cancel;
        esp_display_presenter_buffer_t b = {0};
        if ((err = esp_display_presenter_acquire_buffer(p, &b)) != ESP_OK) goto cancel;
        if (!b.surface.pixels || !b.lease_id || !b.resolve_rows ||
            b.surface.pixel_format != caps.pixel_format ||
            b.capacity_bytes > caps.drawbuf_bytes || b.capacity_bytes < ROW_BYTES) {
            err = ESP_ERR_INVALID_STATE;
            goto cancel;
        }
        size_t rows = 0;
        err = b.resolve_rows(b.resolve_rows_ctx, b.lease_id, ROW_BYTES, HEIGHT - y, &rows);
        if (err != ESP_OK) goto cancel;
        if (!rows || rows > HEIGHT - y || rows > b.capacity_bytes / ROW_BYTES) {
            err = ESP_ERR_INVALID_SIZE;
            goto cancel;
        }
        if ((err = check_time(&clock)) != ESP_OK) goto cancel;
        /* Nonblack diagnostic bands make omitted/repeated rows distinguishable.
         * Equal bytes make the pattern independent of the panel byte swap. */
        for (size_t row = 0; row < rows; ++row) {
            const int shade = 0x21 + (int)((y + row) / 60) * 8;
            memset((uint8_t *)b.surface.pixels + row * ROW_BYTES, shade, ROW_BYTES);
        }
        const esp_display_present_area_t area = {0, (int)y, WIDTH-1, (int)(y+rows-1)};
        if ((err = esp_display_presenter_submit_buffer(p, &b, &area, ROW_BYTES)) != ESP_OK)
            goto cancel;
        y += rows;
    }
    if ((err = check_time(&clock)) != ESP_OK) goto cancel;
    const uint32_t remaining_ms = (uint32_t)((clock.limit - (clock.last - clock.start)) / 1000);
    if (!remaining_ms) { err = ESP_ERR_TIMEOUT; goto cancel; }
    const esp_display_presenter_submit_t submission = {
        .coverage = ESP_DISPLAY_PRESENT_COVERAGE_FULL,
    };
    uint64_t ticket = 0;
    if ((err = loom_presenter_commit_exact(p, &submission, remaining_ms, &ticket)) != ESP_OK)
        goto cancel; /* Stock cancel is a no-op after the active frame resets. */
    if ((err = check_time(&clock)) != ESP_OK) return err;
    if (!ticket || !display_service_presenter_validate(binding->producer, binding->generation))
        return ESP_ERR_INVALID_STATE;
    if ((err = check_time(&clock)) != ESP_OK) return err;
    *out = (loom_first_frame_t){ .binding = *binding, .full_frame_completed = true };
    return ESP_OK;

cancel:
    esp_display_presenter_cancel_frame(p);
    return err;
}
