#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef int esp_err_t;
enum { ESP_OK, ESP_ERR_INVALID_ARG, ESP_ERR_INVALID_STATE, ESP_FAIL };
#define IRAM_ATTR
typedef struct fake_touch *esp_lcd_touch_handle_t;
typedef void (*touch_cb)(esp_lcd_touch_handle_t);
struct fake_touch {
    struct { touch_cb interrupt_callback; } config;
};
typedef struct { int32_t x, y; uint8_t track_id; } esp_lcd_touch_point_data_t;
typedef struct {
    uint8_t count;
    struct { uint8_t id; int32_t x, y; } points[1];
} display_service_touch_snapshot_t;
struct display_service_session_t {
    bool active, touch_irq_active;
    uint32_t touch_irq_sequence, touch_irq_consumed;
    uint8_t touch_cached_count;
    esp_lcd_touch_point_data_t touch_cached_points[1];
    void *raw_touch_task, *lvgl_display;
};
static struct { struct display_service_session_t sessions[1]; } s_display;
typedef void *TaskHandle_t;
typedef bool BaseType_t;
#define pdFALSE false
#define vTaskNotifyGiveFromISR(task, _) assert(!(task))
#define portYIELD_FROM_ISR(woken) assert(!(woken))

static void display_service_touch_wake_from_isr(void);
static esp_err_t registration = ESP_OK;
static unsigned registrations;
static esp_err_t esp_lcd_touch_register_interrupt_callback(esp_lcd_touch_handle_t touch, touch_cb cb)
{
    ++registrations;
    if (registration == ESP_OK) touch->config.interrupt_callback = cb;
    return registration;
}

#include "loom_touch_irq.inc"

static bool held;
static unsigned reads;
static esp_err_t esp_lcd_touch_read_data(esp_lcd_touch_handle_t touch)
{
    assert(touch != NULL);
    ++reads;
    return ESP_OK;
}
static esp_err_t esp_lcd_touch_get_data(esp_lcd_touch_handle_t touch,
    esp_lcd_touch_point_data_t *points, uint8_t *count, uint8_t max)
{
    assert(touch && max == 1);
    *count = held;
    if (held) points[0] = (esp_lcd_touch_point_data_t){.x = 240, .y = 356, .track_id = 1};
    return ESP_OK;
}
static bool display_service_session_valid_internal(struct display_service_session_t *s)
{ return s && s->active; }
static esp_err_t display_service_map_touch_internal(int32_t *x, int32_t *y)
{ assert(*x == 240 && *y == 356); return ESP_OK; }
static void display_service_notify_touch_internal(const display_service_touch_snapshot_t *s)
{ assert(s->count <= 1); }
static int32_t lv_display_get_vertical_resolution(void *display)
{ assert(display); return 480; }
static bool display_service_process_exit_gesture_internal(struct display_service_session_t *s,
    const display_service_touch_snapshot_t *snapshot, int32_t height)
{ assert(s && snapshot && height == 480); return false; }

/* Exact routines extracted from the hash-verified, unchanged display service. */
#include "stock_touch_functions.inc"

int main(void)
{
    struct fake_touch touch = {0};
    struct display_service_session_t *s = &s_display.sessions[0];
    assert(loom_touch_attach(NULL) == ESP_ERR_INVALID_ARG && registrations == 0);
    registration = ESP_FAIL;
    assert(loom_touch_attach(&touch) == ESP_FAIL && !touch.config.interrupt_callback);
    registration = ESP_OK;
    assert(loom_touch_attach(&touch) == ESP_OK && touch.config.interrupt_callback);
    assert(loom_touch_attach(&touch) == ESP_ERR_INVALID_STATE && registrations == 2);
    puts("PASS driver registration, error propagation and existing-owner guard");

    touch.config.interrupt_callback(&touch);
    assert(s->touch_irq_sequence == 0);
    s->active = s->touch_irq_active = true;
    s->lvgl_display = s;
    s->touch_irq_sequence = 1; /* Same one-time priming as session open. */
    esp_lcd_touch_point_data_t point;
    uint8_t count;
    assert(display_service_lvgl_touch_read(&touch, &point, &count, 1, s) == ESP_OK);
    assert(count == 0 && reads == 1);
    held = true;
    /* Reproduce 502: the sample stays invisible until a real driver's
     * callback announces it. The callback itself must never read I2C. */
    assert(display_service_lvgl_touch_read(&touch, &point, &count, 1, s) == ESP_OK);
    assert(count == 0 && reads == 1);
    touch.config.interrupt_callback(&touch);
    assert(reads == 1);
    assert(display_service_lvgl_touch_read(&touch, &point, &count, 1, s) == ESP_OK);
    assert(count == 1 && point.x == 240 && point.y == 356 && reads == 2);
    assert(display_service_lvgl_touch_read(&touch, &point, &count, 1, s) == ESP_OK);
    assert(count == 1 && reads == 2);
    held = false;
    touch.config.interrupt_callback(&touch);
    assert(reads == 2);
    assert(display_service_lvgl_touch_read(&touch, &point, &count, 1, s) == ESP_OK);
    assert(count == 0 && reads == 3);
    s->touch_irq_active = false;
    touch.config.interrupt_callback(&touch);
    assert(s->touch_irq_sequence == s->touch_irq_consumed);
    puts("PASS 502 reproduction and 503 press/release via original LVGL input service");
}
