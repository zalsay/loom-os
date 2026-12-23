/* The input target never moves. Only its non-interactive grip follows the drag.
 * This callback runs under LVGL's lock: send a queued event, never stop Lua here. */
typedef struct {
    lv_obj_t *grip;
    lv_point_t start;
    uint32_t tick;
    bool tracking;
} edge645_t;

static void edge645_move(edge645_t *edge, int lift)
{
    lv_obj_set_y(edge->grip,11-lift);
    lv_obj_set_style_bg_opa(edge->grip,lift ? LV_OPA_COVER : LV_OPA_70,0);
}

static void edge645_event(lv_event_t *event)
{
    edge645_t *edge=lv_event_get_user_data(event);
    lv_event_code_t code=lv_event_get_code(event);
    if(code==LV_EVENT_DELETE) { lv_free(edge); return; }
    if(code!=LV_EVENT_PRESSED && code!=LV_EVENT_PRESSING &&
       code!=LV_EVENT_RELEASED && code!=LV_EVENT_PRESS_LOST) return;
    lv_indev_t *in=lv_indev_active();
    if(code==LV_EVENT_PRESS_LOST || !in || lv_indev_get_type(in)!=LV_INDEV_TYPE_POINTER) {
        edge->tracking=false;
        edge645_move(edge,0);
        return;
    }
    lv_point_t p;
    lv_indev_get_point(in,&p);
    if(code==LV_EVENT_PRESSED) {
        edge->start=p;
        edge->tick=lv_tick_get();
        edge->tracking=true;
        return;
    }
    if(!edge->tracking) return;
    int up=edge->start.y-p.y, side=p.x-edge->start.x;
    if(side<0) side=-side;
    if(lv_tick_elaps(edge->tick)>900 || up < -16 || (side>32 && side>up)) {
        edge->tracking=false;
        edge645_move(edge,0);
        return;
    }
    if(code==LV_EVENT_PRESSING) {
        edge645_move(edge,up<8 ? 0 : up>=64 ? 8 : up/8);
        return;
    }
    edge->tracking=false;
    edge645_move(edge,0);
    if(up>=64 && up*2>=side*3)
        lv_obj_send_event(lv_event_get_current_target(event),LV_EVENT_READY,NULL);
}

static bool edge645_bind(lv_obj_t *obj)
{
    edge645_t *edge=lv_malloc_zeroed(sizeof *edge);
    if(!edge) return false;
    lv_obj_remove_flag(obj,LV_OBJ_FLAG_SCROLLABLE|LV_OBJ_FLAG_SCROLL_CHAIN|LV_OBJ_FLAG_CLICK_FOCUSABLE);
    lv_obj_add_flag(obj,LV_OBJ_FLAG_CLICKABLE|LV_OBJ_FLAG_PRESS_LOCK);
    edge->grip=lv_obj_create(obj);
    if(!edge->grip) { lv_free(edge); return false; }
    lv_obj_remove_style_all(edge->grip);
    lv_obj_remove_flag(edge->grip,LV_OBJ_FLAG_CLICKABLE|LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_size(edge->grip,104,6);
    lv_obj_align(edge->grip,LV_ALIGN_TOP_MID,0,11);
    lv_obj_set_style_radius(edge->grip,3,0);
    lv_obj_set_style_bg_color(edge->grip,lv_color_hex(0xF4F4F5),0);
    edge645_move(edge,0);
    if(!lv_obj_add_event_cb(obj,edge645_event,LV_EVENT_ALL,edge)) { lv_free(edge); return false; }
    return true;
}
