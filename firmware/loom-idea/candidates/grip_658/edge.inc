/* One foreground App on the borrowed display. The reader and widget teardown
 * run under the same LVGL lock. Never execute Lua on the input task. */
static struct {
    lv_obj_t *bar, *grip;
    lv_indev_t *pointer;
    lv_point_t start;
    uint32_t since;
    int lift, threshold;
    bool down, tracking, armed;
} edge658;

static void grip658_move(int lift)
{
    if (lift == edge658.lift) return;
    edge658.lift = lift;
    lv_obj_set_y(edge658.grip, 11-lift);
    lv_obj_set_style_bg_opa(edge658.grip, lift ? LV_OPA_COVER : LV_OPA_70, 0);
}

static void grip658_cancel(void)
{
    edge658.tracking = edge658.armed = false;
    grip658_move(0);
}

/* Called on fresh mapped reports, before LVGL assigns points to App widgets.
 * A central start just above the bar remains an ordinary App tap unless the
 * drag qualifies. Ignore stale coordinates on release and reject multi-touch. */
void loom658_touch(lv_indev_t *input, int count, int x, int y)
{
    if (!edge658.bar || input != edge658.pointer) return;
    if (count != 1) {
        bool home = count == 0 && edge658.tracking && edge658.armed &&
                    lv_tick_elaps(edge658.since) <= 1200;
        edge658.down = count > 0;
        grip658_cancel();
        if (home) {
            lv_indev_wait_release(input); /* cancel the underlying App click */
            lv_obj_send_event(edge658.bar, LV_EVENT_READY, NULL);
        }
        return;
    }
    if (!edge658.down) {
        edge658.down = true;
        bool center = x >= 128 && x < 352;
        if (y < (center ? 416 : 452)) return;
        edge658.start = (lv_point_t){x,y};
        edge658.since = lv_tick_get();
        edge658.threshold = center ? 36 : 52;
        edge658.tracking = true;
        return;
    }
    if (!edge658.tracking) return;
    int up = edge658.start.y-y, side = x-edge658.start.x;
    if (side < 0) side = -side;
    if (lv_tick_elaps(edge658.since) > 1200 || up < -20 || (side > 44 && side > up)) {
        grip658_cancel();
        return;
    }
    /* A little hysteresis tolerates fingertip roll just before lift-off. */
    int limit = edge658.threshold - (edge658.armed ? 10 : 0);
    edge658.armed = up >= limit && up*5 >= side*6;
    int lift = up < 6 ? 0 : up*7/edge658.threshold;
    grip658_move(edge658.armed ? 8 : (lift > 7 ? 7 : lift));
}

static void grip658_delete(lv_event_t *event)
{
    if (edge658.bar != lv_event_get_current_target(event)) return;
    for (lv_indev_t *p=lv_indev_get_next(NULL); p; p=lv_indev_get_next(p)) {
        if (p == edge658.pointer && lv_indev_get_read_timer(p))
            lv_timer_set_period(lv_indev_get_read_timer(p), LV_DEF_REFR_PERIOD);
    }
    memset(&edge658, 0, sizeof edge658);
}

static bool edge645_bind(lv_obj_t *obj)
{
    if (edge658.bar) return false;
    lv_indev_t *p=lv_indev_get_next(NULL);
    while (p && (lv_indev_get_type(p)!=LV_INDEV_TYPE_POINTER ||
                 lv_indev_get_display(p)!=lv_obj_get_display(obj))) p=lv_indev_get_next(p);
    if (!p || !lv_indev_get_read_timer(p)) return false;
    lv_obj_remove_flag(obj,LV_OBJ_FLAG_SCROLLABLE|LV_OBJ_FLAG_SCROLL_CHAIN|LV_OBJ_FLAG_CLICK_FOCUSABLE);
    lv_obj_add_flag(obj,LV_OBJ_FLAG_CLICKABLE|LV_OBJ_FLAG_PRESS_LOCK);
    lv_obj_t *grip=lv_obj_create(obj);
    if (!grip || !lv_obj_add_event_cb(obj,grip658_delete,LV_EVENT_DELETE,NULL)) return false;
    lv_obj_remove_style_all(grip);
    lv_obj_remove_flag(grip,LV_OBJ_FLAG_CLICKABLE|LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_size(grip,120,6);
    lv_obj_align(grip,LV_ALIGN_TOP_MID,0,11);
    lv_obj_set_style_radius(grip,3,0);
    lv_obj_set_style_bg_color(grip,lv_color_hex(0xF4F4F5),0);
    lv_obj_set_style_bg_opa(grip,LV_OPA_70,0);
    edge658.bar=obj;
    edge658.grip=grip;
    edge658.pointer=p;
    edge658.down=lv_indev_get_state(p)==LV_INDEV_STATE_PRESSED;
    lv_timer_set_period(lv_indev_get_read_timer(p),10);
    return true;
}
