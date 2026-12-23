/* Only launcher tiles opt in. PRESS_LOCK keeps the original hit target during
 * a drag; decide once at release. Queue via existing events, never call Lua here. */
typedef struct {
    lv_point_t origin;
    uint32_t start;
    bool tracking, moved, suppress, details;
} loom637_drag_t;

static void loom637_event(lv_event_t *e)
{
    loom637_drag_t *d=lv_event_get_user_data(e);
    lv_event_code_t code=lv_event_get_code(e);
    if(code==LV_EVENT_DELETE) { lv_free(d); return; }
    if(code==LV_EVENT_CLICKED) {
        if(d->suppress) lv_event_stop_processing(e);
        return;
    }
    if(code==LV_EVENT_PRESS_LOST) { d->tracking=false; d->suppress=true; return; }
    if(code!=LV_EVENT_PRESSED && code!=LV_EVENT_PRESSING && code!=LV_EVENT_RELEASED) return;
    lv_indev_t *in=lv_indev_active();
    if(!in || lv_indev_get_type(in)!=LV_INDEV_TYPE_POINTER) {
        d->tracking=false; d->suppress=false; return;
    }
    lv_point_t p;
    lv_indev_get_point(in,&p);
    if(code==LV_EVENT_PRESSED) {
        d->tracking=true;
        d->suppress=d->moved=false;
        d->origin=p;
        d->start=lv_tick_get();
        return;
    }
    if(!d->tracking) return;
    int dx=p.x-d->origin.x,dy=p.y-d->origin.y;
    int x=dx<0?-dx:dx, y=dy<0?-dy:dy;
    if(x>16 || y>16) d->moved=true;
    if(code!=LV_EVENT_RELEASED) return;
    d->tracking=false;
    d->suppress=d->moved;
    lv_obj_t *target=lv_event_get_current_target(e);
    if(x>=48 && x*2>=y*3) {
        lv_obj_send_event(target,dx<0?LV_EVENT_READY:LV_EVENT_CANCEL,NULL);
    } else if(!d->moved && d->details && lv_tick_elaps(d->start)>=550) {
        d->suppress=true;
        lv_obj_send_event(target,LV_EVENT_VALUE_CHANGED,NULL);
    }
}

static bool loom637_bind(lv_obj_t *obj,int mode)
{
    if(mode==3 && lv_obj_has_class(obj,&lv_label_class)) {
        lv_obj_set_style_text_align(obj,LV_TEXT_ALIGN_CENTER,0);
        lv_label_set_long_mode(obj,LV_LABEL_LONG_DOT);
        lv_obj_set_height(obj,lv_font_get_line_height(lv_obj_get_style_text_font(obj,0)));
        return true;
    }
    if(mode!=1 && mode!=2 && mode!=4) return true;
    loom637_drag_t *d=lv_malloc_zeroed(sizeof *d);
    if(!d) return false;
    d->details=mode==2;
    lv_obj_remove_flag(obj,LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_add_flag(obj,LV_OBJ_FLAG_CLICKABLE|LV_OBJ_FLAG_PRESS_LOCK);
    if(mode!=4) lv_obj_set_style_opa(obj,LV_OPA_70,LV_STATE_PRESSED);
    if(!lv_obj_add_event_cb(obj,loom637_event,LV_EVENT_ALL,d)) { lv_free(d); return false; }
    return true;
}
