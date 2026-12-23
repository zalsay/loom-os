/* Standalone IDEA has no GSP owner. Bridge the existing touch driver IRQ
 * to display_service; keep I2C reads and LVGL work on the existing task. */
static void IRAM_ATTR loom_touch_irq(esp_lcd_touch_handle_t touch)
{
    (void)touch;
    display_service_touch_wake_from_isr();
}

static esp_err_t loom_touch_attach(esp_lcd_touch_handle_t touch)
{
    if (!touch) return ESP_ERR_INVALID_ARG;
    if (touch->config.interrupt_callback) return ESP_ERR_INVALID_STATE;
    return esp_lcd_touch_register_interrupt_callback(touch, loom_touch_irq);
}
