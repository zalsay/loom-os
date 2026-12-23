#include "bootstrap.h"
#include "renderer.h"
#include "esp_board_manager.h"
#include "esp_board_manager_defs.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static const char *const TAG = "loom_idea_boot";

/* Baseline-only image. Reject handoff rather than claiming it is supported.
 * Nothing in this entrypoint opens a session or runs Runtime. */
static esp_err_t no_quiesce(void *ctx, uint32_t ms)
{
    (void)ctx; (void)ms;
    return ESP_ERR_NOT_SUPPORTED;
}

static esp_err_t no_activate(void *ctx, esp_display_presenter_t *p, uint32_t generation)
{
    (void)ctx; (void)p; (void)generation;
    return ESP_ERR_NOT_SUPPORTED;
}

static const display_service_present_producer_ops_t boot_ops = {
    .quiesce = no_quiesce, .activate = no_activate,
};
static const loom_baseline_renderer_t boot_renderer = {
    .handoff_ops = &boot_ops, .start_and_wait = loom_render_start_frame,
};

static void boot_once(void)
{
    /* The frozen board profile's lcd_power_ctrl references gpio_lcd_en
     * (default active level); display_lcd references its own SPI bus. */
    esp_err_t err = esp_board_manager_init_device_by_name("lcd_power_ctrl");
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "baseline blocked: lcd power: %s", esp_err_to_name(err));
        return;
    }
    err = esp_board_manager_init_device_by_name(ESP_BOARD_DEVICE_NAME_DISPLAY_LCD);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "baseline blocked: lcd panel: %s", esp_err_to_name(err));
        return;
    }
    loom_baseline_start_receipt_t receipt = {0};
    int status = loom_baseline_start((uintptr_t)xTaskGetCurrentTaskHandle(), 2500,
                                     &boot_renderer, &receipt);
    if (status == LOOM_OK && receipt.stage == LOOM_BASELINE_FIRST_FRAME_ACK) {
        ESP_LOGI(TAG, "presenter baseline first-frame ack; runtime_ready=false");
    } else {
        ESP_LOGE(TAG, "baseline isolated: result=%d register=%d render=%d",
                 status, (int)receipt.registration_result, (int)receipt.renderer_result);
    }
}

void app_main(void)
{
    boot_once();
    /* ESP-IDF would delete this task if app_main returned. Keep the task
     * and all claimed ownership alive; no auto retry or implicit cleanup. */
    for (;;) vTaskDelay(pdMS_TO_TICKS(1000));
}
