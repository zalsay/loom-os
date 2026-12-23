/* Only hardware and task ownership are simulated. Use actual display service
 * gesture, touch reader, adapter, LVGL pointer dispatch and native grip. */
#include <stdlib.h>
typedef int esp_err_t;
#define ESP_OK 0
#define ESP_ERR_INVALID_ARG 1
#define ESP_LOGI(...) ((void)0)
#define CONFIG_ESP_LCD_TOUCH_MAX_POINTS 1
typedef void *esp_lcd_touch_handle_t;
typedef struct { int32_t x,y; uint8_t track_id; } esp_lcd_touch_point_data_t;
typedef struct { uint8_t count; struct { int32_t x,y,id; } points[1]; } display_service_touch_snapshot_t;
typedef int (*reader_t)(void *,esp_lcd_touch_point_data_t *,uint8_t *,uint8_t,void *);
typedef struct { reader_t custom_touch_read; void *user_ctx; } esp_lv_adapter_touch_callbacks_t;
struct display_service_session_t {
    bool exit_gesture_tracking,exit_gesture_captured,exit_request_sent;
    int32_t exit_gesture_start_y;
    unsigned touch_irq_sequence,touch_irq_consumed;
    uint8_t touch_cached_count;
    esp_lcd_touch_point_data_t touch_cached_points[1];
    lv_display_t *lvgl_display;
    void (*exit_request_cb)(struct display_service_session_t *,void *);
    void *cleanup_user_ctx;
};
static bool display_service_session_valid_internal(struct display_service_session_t *s) { return s!=NULL; }
static int esp_lcd_touch_read_data(void *tp) { assert(tp); return ESP_OK; }
static int esp_lcd_touch_get_data(void *tp,esp_lcd_touch_point_data_t *out,uint8_t *count,uint8_t max) {
    assert(tp && max==1);
    *count=pointer_state==LV_INDEV_STATE_PRESSED;
    *out=(esp_lcd_touch_point_data_t){point.x,point.y,1};
    return ESP_OK;
}
static int display_service_map_touch_internal(int32_t *x,int32_t *y) { return ESP_OK; }
static void display_service_notify_touch_internal(const display_service_touch_snapshot_t *s) {}
#include "touch_functions.inc"
#undef ESP_LOGI
#undef ESP_ERR_INVALID_ARG
#undef ESP_OK
static unsigned exits;
static void exit_cb(struct display_service_session_t *s,void *ctx) { exits++; }
static void read_pointer(lv_indev_t *device,lv_indev_data_t *sample) {
    static struct display_service_session_t session;
    static esp_lv_adapter_touch_ctx_t adapter;
    if (!adapter.handle) {
        session.lvgl_display=lv_display_get_default();
        adapter.handle=&session;
        adapter.scale.x=adapter.scale.y=1;
        adapter.callbacks.user_ctx=&session;
        adapter.callbacks.custom_touch_read=getenv("STOCK654")?reader654:reader656;
        lv_indev_set_driver_data(device,&adapter);
        struct display_service_session_t shell={.exit_request_cb=exit_cb,.lvgl_display=session.lvgl_display};
        esp_lcd_touch_point_data_t pt;
        uint8_t count;
        lv_point_t saved=point;
        lv_indev_state_t state=pointer_state;
        int ys[]={466,420,370,342,342};
        for(int i=0;i<5;i++){
            shell.touch_irq_sequence++;
            point=(lv_point_t){240,ys[i]};
            pointer_state=i<4?LV_INDEV_STATE_PRESSED:LV_INDEV_STATE_RELEASED;
            assert(!reader656(&shell,&pt,&count,1,&shell));
            assert(count==(i<2));
        }
        assert(exits==1);
        point=saved;
        pointer_state=state;
    }
    session.touch_irq_sequence++;
    lvgl_touch_read(device,sample);
}
