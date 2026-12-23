/* One foreground App on the borrowed display. The reader and widget teardown
 * run under the same LVGL lock. Never execute Lua on the input task. */
static struct {
    lv_obj_t *bar, *grip;
    lv_indev_t *pointer;
    lv_point_t start;
    uint32_t since;
    int lift, threshold;
    bool down, tracking, armed, tap;
    unsigned samples, peak, zone;
} edge660;

/* One atomic, boot-local summary; no raw coordinates or App content on USB. */
#include <stdatomic.h>
static atomic_uint grip_status;
static unsigned grip_serial;
enum { G_IDLE, G_START, G_OUTSIDE, G_TRACK, G_ARMED, G_SHORT,
       G_CANCEL, G_TIMEOUT, G_MULTI, G_IO, G_SWIPE, G_TAP };
uint32_t loom660_status(void) { return atomic_load(&grip_status); }
static void grip_report(unsigned why)
{
    atomic_store(&grip_status, 1u<<31 | (grip_serial & 255u)<<23 |
        edge660.zone<<21 | edge660.samples<<13 | edge660.peak<<5 | why);
}

static void grip660_move(int lift)
{
    if (lift == edge660.lift) return;
    edge660.lift = lift;
    lv_obj_set_y(edge660.grip, 11-lift);
    lv_obj_set_style_bg_opa(edge660.grip, lift ? LV_OPA_COVER : LV_OPA_70, 0);
}

static void grip660_cancel(void)
{
    edge660.tracking = edge660.armed = false;
    grip660_move(0);
}

/* Only the active App gets priority over a shell exit callback. Run before
 * hit-testing. Mirror LVGL rotation on a copy, never change the actual report. */
bool loom660_touch(lv_indev_t *input, int count, int x, int y)
{
    if (!edge660.bar || input != edge660.pointer) return false;
    if (count != 1) {
        bool tracked = edge660.tracking;
        bool swipe = tracked && edge660.armed;
        bool tap = tracked && edge660.tap;
        uint32_t age = lv_tick_elaps(edge660.since);
        grip660_cancel();
        edge660.down = count != 0;
        if (count != 0) grip_report(count<0 ? G_IO : G_MULTI);
        else if (tracked) {
            if (age > 1200) grip_report(G_TIMEOUT);
            else if (swipe || (tap && age <= 500)) {
                grip_report(swipe ? G_SWIPE : G_TAP);
                lv_indev_wait_release(input);
                lv_obj_send_event(edge660.bar, LV_EVENT_READY, NULL);
            } else grip_report(G_SHORT);
        }
        return true;
    }
    lv_point_t pt={x,y};
    lv_display_rotate_point(lv_indev_get_display(input), &pt);
    x=pt.x; y=pt.y;
    if (!edge660.down) {
        grip_serial++;
        edge660.down=true;
        edge660.samples=1;
        edge660.peak=0;
        bool center=x>=128 && x<352;
        bool grip=x>=160 && x<320 && y>=452;
        edge660.zone=grip ? 3 : y>=452 ? 2 : center && y>=416 ? 1 : 0;
        if (!edge660.zone) { grip_report(G_OUTSIDE); return true; }
        edge660.start=pt;
        edge660.since=lv_tick_get();
        edge660.threshold=grip ? 16 : center ? 36 : 52;
        edge660.tap=grip;
        edge660.tracking=true;
        grip660_move(2);
        grip_report(G_START);
        return true;
    }
    if (!edge660.tracking) return true;
    if (edge660.samples<255) edge660.samples++;
    int up=edge660.start.y-y, side=x-edge660.start.x;
    if (side<0) side=-side;
    if (up>(int)edge660.peak) edge660.peak=up>255 ? 255 : (unsigned)up;
    bool expired=lv_tick_elaps(edge660.since)>1200;
    if (expired || up < -20 || (side>44 && side>up) ||
        (edge660.peak>=16 && up+16<(int)edge660.peak && up<edge660.threshold)) {
        grip660_cancel();
        grip_report(expired ? G_TIMEOUT : G_CANCEL);
        return true;
    }
    /* Keep single-report flicks on the actual handle usable as taps.
     * Content taps above the footer still belong to the App. */
    if (side>14 || up>15 || up < -12) edge660.tap=false;
    int limit=edge660.threshold-(edge660.armed ? (edge660.threshold==16 ? 4 : 10) : 0);
    edge660.armed=up>=limit && up*5>=side*6;
    int lift=up<6 ? 2 : 2+up*5/edge660.threshold;
    grip660_move(edge660.armed ? 8 : lift>7 ? 7 : lift);
    grip_report(edge660.armed ? G_ARMED : G_TRACK);
    return true;
}

static void grip660_delete(lv_event_t *event)
{
    if (edge660.bar != lv_event_get_current_target(event)) return;
    for (lv_indev_t *p=lv_indev_get_next(NULL); p; p=lv_indev_get_next(p)) {
        if (p == edge660.pointer && lv_indev_get_read_timer(p))
            lv_timer_set_period(lv_indev_get_read_timer(p), LV_DEF_REFR_PERIOD);
    }
    atomic_fetch_and(&grip_status, 0x7fffffffu);
    memset(&edge660, 0, sizeof edge660);
}

static bool edge645_bind(lv_obj_t *obj)
{
    if (edge660.bar) return false;
    lv_indev_t *p=lv_indev_get_next(NULL);
    while (p && (lv_indev_get_type(p)!=LV_INDEV_TYPE_POINTER ||
                 lv_indev_get_display(p)!=lv_obj_get_display(obj))) p=lv_indev_get_next(p);
    if (!p || !lv_indev_get_read_timer(p)) return false;
    lv_obj_remove_flag(obj,LV_OBJ_FLAG_SCROLLABLE|LV_OBJ_FLAG_SCROLL_CHAIN|LV_OBJ_FLAG_CLICK_FOCUSABLE);
    lv_obj_add_flag(obj,LV_OBJ_FLAG_CLICKABLE|LV_OBJ_FLAG_PRESS_LOCK);
    lv_obj_t *grip=lv_obj_create(obj);
    if (!grip || !lv_obj_add_event_cb(obj,grip660_delete,LV_EVENT_DELETE,NULL)) return false;
    lv_obj_remove_style_all(grip);
    lv_obj_remove_flag(grip,LV_OBJ_FLAG_CLICKABLE|LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_size(grip,120,6);
    lv_obj_align(grip,LV_ALIGN_TOP_MID,0,11);
    lv_obj_set_style_radius(grip,3,0);
    lv_obj_set_style_bg_color(grip,lv_color_hex(0xF4F4F5),0);
    lv_obj_set_style_bg_opa(grip,LV_OPA_70,0);
    edge660.bar=obj;
    edge660.grip=grip;
    edge660.pointer=p;
    edge660.down=lv_indev_get_state(p)==LV_INDEV_STATE_PRESSED;
    lv_timer_set_period(lv_indev_get_read_timer(p),10);
    grip_report(G_IDLE);
    return true;
}
