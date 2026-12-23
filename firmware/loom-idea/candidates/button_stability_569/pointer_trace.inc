/* Native LVGL host instrumentation: no USB, display, or external input. */
static int pointer_trace(lua_State *L)
{
    point = (lv_point_t){(int)luaL_checkinteger(L, 1), (int)luaL_checkinteger(L, 2)};
    pointer_state = lua_toboolean(L, 3) ? LV_INDEV_STATE_PRESSED : LV_INDEV_STATE_RELEASED;
    lv_obj_update_layout(lv_screen_active());
    lv_indev_read(pointer);
    return 0;
}

static void dump_tree(FILE *fp, lv_obj_t *obj, int depth)
{
    lv_area_t a;
    lv_obj_get_coords(obj, &a);
    lv_state_t state = lv_obj_get_state(obj);
    const char *kind = lv_obj_has_class(obj, &lv_button_class) ? "button" :
                       lv_obj_has_class(obj, &lv_label_class) ? "label" : "box";
    const char *text = *(kind + 0) == 'l' ? lv_label_get_text(obj) : "";
    fprintf(fp, "%d\t%s\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%s\n",
            depth, kind, (int)a.x1, (int)a.y1, (int)a.x2, (int)a.y2,
            (int)lv_obj_get_style_transform_width(obj, LV_PART_MAIN),
            (int)lv_obj_get_style_transform_height(obj, LV_PART_MAIN),
            (int)lv_obj_get_scroll_y(obj), !!(state & LV_STATE_PRESSED), !!(state & LV_STATE_FOCUSED),
            (int)lv_obj_get_style_recolor_opa(obj, LV_PART_MAIN), (int)lv_obj_get_style_opa(obj, LV_PART_MAIN),
            text);
    for (uint32_t i = 0; i < lv_obj_get_child_count(obj); i++) {
        dump_tree(fp, lv_obj_get_child(obj, i), depth + 1);
    }
}

static int metrics(lua_State *L)
{
    FILE *fp = fopen(luaL_checkstring(L, 1), "wbx");
    assert(fp);
    lv_obj_t *active = lv_screen_active();
    lv_obj_update_layout(active);
    dump_tree(fp, active, 0);
    assert(fclose(fp) == 0);
    return 0;
}

static int scroll_fixture(lua_State *L)
{
    lv_obj_t *active = lv_screen_active();
    lv_obj_clean(active);
    lv_obj_t *list = lv_obj_create(active);
    lv_obj_set_size(list, 250, 140);
    lv_obj_align(list, LV_ALIGN_TOP_LEFT, 80, 130);
    lv_obj_set_scroll_dir(list, LV_DIR_VER);
    lv_group_t *group = lv_group_create();
    lv_obj_t *tail = NULL;
    for (int i = 0; i < 6; i++) {
        lv_obj_t *button = lv_button_create(list);
        if (lua_toboolean(L, 1)) loom_stationary_press_569(button);

        lv_obj_set_size(button, 150, 58);
        lv_obj_align(button, LV_ALIGN_TOP_LEFT, 28, i * 70);
        lv_group_add_obj(group, button);
        if (i == 5) tail = button;
    }
    lv_obj_update_layout(active);
    assert(lv_obj_get_scroll_y(list) == 0);
    lv_group_focus_obj(tail);
    for (int i = 0; i < 18; i++) {
        lv_tick_inc(20);
        lv_anim_refr_now();
    }
    lv_obj_update_layout(active);
    lua_pushinteger(L, lv_obj_get_scroll_y(list));
    lv_group_delete(group);
    lv_obj_scroll_to_y(list, 0, LV_ANIM_OFF);
    lv_obj_update_layout(active);
    return 1;
}
