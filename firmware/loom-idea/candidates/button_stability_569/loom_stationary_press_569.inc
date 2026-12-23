/* Keep the configured theme's press recolor and focus outline; cancel only
 * its decorative grow transform on buttons that explicitly opt in. */
static __attribute__((noinline)) void loom_stationary_press_569(lv_obj_t *obj)
{
    const lv_style_selector_t pressed = LV_PART_MAIN | LV_STATE_PRESSED;
    lv_obj_set_style_transform_width(obj, 0, pressed);
    lv_obj_set_style_transform_height(obj, 0, pressed);
}
