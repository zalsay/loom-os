/* Included by loom_display.c. The click callback only queues one event. */
#include "loom_manual_gate.h"

LV_FONT_DECLARE(lv_font_montserrat_36)
static atomic_uint manual_state = ATOMIC_VAR_INIT(MANUAL_CLOSED);

static void loom_large_text(lv_obj_t *label, const char *text)
{
    lv_label_set_text(label, text);
    lv_obj_set_style_text_font(label, &lv_font_montserrat_36, 0);
    lv_obj_set_style_text_color(label, lv_color_hex(0xffffff), 0);
    lv_obj_set_style_text_align(label, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_style_text_line_space(label, 8, 0);
}

static void loom_open_clicked(lv_event_t *event)
{
    lv_obj_t *button = lv_event_get_current_target_obj(event);
    lv_indev_t *input = lv_event_get_indev(event);
    if (!button || lv_event_get_target_obj(event) != button || !input ||
            lv_indev_get_type(input) != LV_INDEV_TYPE_POINTER ||
            lv_indev_get_display(input) != lv_obj_get_display(button) ||
            lv_display_get_screen_active(lv_obj_get_display(button)) != lv_obj_get_screen(button))
        return;
    (void)loom_manual_move(&manual_state, MANUAL_READY, MANUAL_QUEUED);
}

static bool loom_make_diagnostic(lv_obj_t *screen)
{
    if (!screen) return false;
    lv_obj_set_style_bg_color(screen, lv_color_hex(0x14202c), 0);
    lv_obj_t *headline = lv_label_create(screen);
    if (!headline) return false;
    loom_large_text(headline, "LOOM IDEA\nDISPLAY\nDIAGNOSTIC");
    lv_obj_align(headline, LV_ALIGN_CENTER, 0, -55);

    lv_obj_t *button = lv_button_create(screen);
    if (!button) return false;
    lv_obj_set_size(button, 300, 82);
    lv_obj_align(button, LV_ALIGN_CENTER, 0, 116);
    lv_obj_set_style_bg_color(button, lv_color_hex(0x205b89), 0);
    lv_obj_t *label = lv_label_create(button);
    if (!label) return false;
    loom_large_text(label, "Open Loom");
    lv_obj_center(label);
    return lv_obj_add_event_cb(button, loom_open_clicked, LV_EVENT_CLICKED, NULL) != NULL;
}

void loom_display_arm_manual(void)
{
    if (enter(false) != LOOM_OK) return;
    if (!report.closed && !report.quarantined && acquired && diagnostic_screen &&
            policy.state == LOOM_OWNER_READY)
        (void)loom_manual_move(&manual_state, MANUAL_CLOSED, MANUAL_READY);
    (void)leave(LOOM_OK);
}

bool loom_display_take_manual(void)
{
    if (enter(false) != LOOM_OK) return false;
    bool queued = loom_manual_move(&manual_state, MANUAL_QUEUED, MANUAL_CONSUMED);
    (void)leave(LOOM_OK);
    return queued;
}
