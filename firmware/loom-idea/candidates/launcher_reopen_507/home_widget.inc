/* Single native Home screen, always reused off-screen for a new Home frame.
 * The LVGL callback never borrows the display or runs Lua. */
#include <string.h>

static lv_obj_t *launcher_home_screen;
static atomic_bool launcher_home_open;

static void launcher_home_clicked(lv_event_t *event)
{
    lv_obj_t *screen = lv_event_get_user_data(event);
    if (lv_event_get_code(event) == LV_EVENT_CLICKED && screen &&
            screen == launcher_home_screen &&
            lv_display_get_screen_active(lv_obj_get_display(screen)) == screen)
        atomic_store(&launcher_home_open, true);
}

bool loom_display_take_home_open(void)
{
    return (uintptr_t)xTaskGetCurrentTaskHandle() == actor() && actor() &&
           atomic_exchange(&launcher_home_open, false);
}

static lv_obj_t *launcher_home_make_locked(lv_display_t *display)
{
    if (launcher_home_screen)
        return lv_obj_get_display(launcher_home_screen) == display ? launcher_home_screen : NULL;

    lv_display_t *previous = lv_display_get_default();
    lv_display_set_default(display);
    lv_obj_t *screen = lv_obj_create(NULL);
    lv_display_set_default(previous);
    if (!screen) return NULL;

    lv_obj_t *title = lv_label_create(screen);
    lv_obj_t *button = title ? lv_button_create(screen) : NULL;
    lv_obj_t *caption = button ? lv_label_create(button) : NULL;
    if (!caption || !lv_obj_add_event_cb(button, launcher_home_clicked, LV_EVENT_CLICKED, screen)) {
        lv_obj_delete(screen);
        return NULL;
    }
    lv_obj_set_style_bg_color(screen, lv_color_hex(0x14202c), 0);
    loom_large_text(title, "LOOM IDEA\nHome");
    lv_obj_align(title, LV_ALIGN_CENTER, 0, -58);
    lv_obj_set_size(button, 280, 72);
    lv_obj_align(button, LV_ALIGN_CENTER, 0, 65);
    loom_large_text(caption, "Open Loom");
    lv_obj_center(caption);
    launcher_home_screen = screen;
    return screen;
}
