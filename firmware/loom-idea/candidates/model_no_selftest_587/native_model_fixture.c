#include "lvgl.h"
#include "lua.h"
#include "lauxlib.h"
#include <assert.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "model_profile_575.h"

static struct { bool admitted; } s_resident_launcher={true};
static bool l565_owner(lua_State *L) { return L && s_resident_launcher.admitted; }
static void *m575_private(size_t n) { return calloc(1,n); }
static atomic_bool m575_lease;
static void *m575_station;
typedef struct { struct { unsigned addr; } ip; } esp_netif_ip_info_t;
#define ESP_OK 0
#define IPSTR "%d.%d.%d.%d"
#define IP2STR(p) 0,0,0,0
static int esp_netif_get_ip_info(void *net,esp_netif_ip_info_t *ip) { (void)net; (void)ip; return -1; }
static bool m575_connect(const char *ssid,const char *pass) { (void)ssid;(void)pass;return false; }
static unsigned loads,saves,workers,deleted_workers;
static bool protected_key=true,allow_spawn=true,save_ok=true;
static int load_result=M575_OK;
static void (*pending_worker)(void*);
static void *worker_arg;
static const char synthetic_key[]="SxMOCK-NOT-A-REAL-KEY-Xz";

static int m575_load(m575_profile_t *p) {
    ++loads;
    if(!protected_key) return M575_UNAVAILABLE;
    if(load_result!=M575_OK) return load_result;
    strcpy(p->endpoint,"https://example.invalid/v1");
    strcpy(p->model,"o3");
    strcpy(p->key,synthetic_key);
    return M575_OK;
}
static bool m575_save(const m575_profile_t *p) {
    ++saves;
    assert(!strcmp(p->key,synthetic_key));
    return save_ok;
}
#define pdPASS 1
#define tskIDLE_PRIORITY 0
static int xTaskCreate(void (*fn)(void*),const char *name,unsigned int bytes,void *arg,int prio,void *id) {
    (void)name; (void)bytes; (void)prio; (void)id;
    if(!allow_spawn) return 0;
    assert(!pending_worker);
    pending_worker=fn; worker_arg=arg; ++workers;
    return pdPASS;
}
static void vTaskDelete(void *ignored) { (void)ignored; ++deleted_workers; }

#define LOOM584_HOST 1
#include "ui_587.inc"

static lv_color_t pixels[480*480];
static void flush(lv_display_t *d,const lv_area_t *a,uint8_t *v) { (void)a;(void)v;lv_display_flush_ready(d); }

static void work(void) {
    assert(pending_worker);
    void (*fn)(void*)=pending_worker; void *arg=worker_arg;
    pending_worker=NULL; worker_arg=NULL;
    fn(arg);
}
static void tick(unsigned n) {
    for(unsigned i=0;i<n;i+=25) { lv_tick_inc(25); lv_timer_handler(); }
}
static lv_obj_t *label_with(lv_obj_t *p,const char *phrase) {
    if(lv_obj_check_type(p,&lv_label_class) && strstr(lv_label_get_text(p),phrase)) return p;
    for(uint32_t i=0;i<lv_obj_get_child_count(p);i++) {
        lv_obj_t *got=label_with(lv_obj_get_child(p,i),phrase);
        if(got) return got;
    }
    return NULL;
}
static void click(const char *label) {
    assert(m575_ui);
    lv_obj_t *target=label_with(m575_ui->box,label);
    assert(target);
    assert(lv_obj_send_event(lv_obj_get_parent(target),LV_EVENT_CLICKED,NULL)==LV_RESULT_OK);
    tick(25);
}
static bool open_model(lua_State *L) {
    lua_settop(L,0); lua_pushinteger(L,M575_MODEL);
    assert(m575_lua_settings(L)==1);
    tick(25);
    return lua_toboolean(L,-1);
}
static void message(const char *value) {
    assert(m575_ui && m575_ui->status && strstr(lv_label_get_text(m575_ui->status),value));
}
int main(void) {
    lv_init();
    lv_display_t *d=lv_display_create(480,480);
    lv_display_set_color_format(d,LV_COLOR_FORMAT_RGB565);
    lv_display_set_buffers(d,pixels,NULL,sizeof pixels,LV_DISPLAY_RENDER_MODE_FULL);
    lv_display_set_flush_cb(d,flush);
    lua_State *L=luaL_newstate(); assert(L);

    assert(open_model(L)); message("Loading");
    assert(!loads && !saves && workers==1);
    assert(label_with(m575_ui->box,"Back")&&!label_with(m575_ui->box,"Save"));
    assert(!open_model(L) && workers==1);
    click("Back"); assert(!m575_ui && m584_job && pending_worker);
    assert(open_model(L)); message("busy"); assert(workers==1);
    work(); tick(150); assert(!m584_job); message("busy");
    click("Back"); assert(!m575_ui);
    puts("native LVGL: page visible before storage, Back responds during a blocked read, no duplicate; stale result discarded");

    assert(open_model(L)); tick(2650); message("timed out");
    assert(label_with(m575_ui->box,"Back")&&!label_with(m575_ui->box,"Save"));
    unsigned loaded=loads;
    work(); tick(150); assert(!m584_job && loads==loaded+1);
    message("timed out");
    click("Back");
    puts("native LVGL: deadline with pending fixture, late success not accepted, accessible Back");

    protected_key=false;
    assert(open_model(L)); loaded=loads;
    work(); tick(150); assert(loads==loaded+1); message("unavailable");
    assert(!label_with(m575_ui->box,"Save")); click("Back");

    allow_spawn=false;
    assert(open_model(L)); message("busy"); assert(!pending_worker&&!m584_job);
    click("Back"); allow_spawn=true; protected_key=true;
    puts("native LVGL: no factory capability or worker allocation fails closed");

    load_result=M575_EMPTY;
    assert(open_model(L)); work(); tick(150); assert(m575_ui->loaded==M575_EMPTY);
    assert(label_with(m575_ui->box,"No API key")); message(""); click("Back");
    load_result=M575_BAD;
    assert(open_model(L)); work(); tick(150); message("Could not read");
    assert(!label_with(m575_ui->box,synthetic_key)); click("Back");
    load_result=M575_OK;
    assert(open_model(L)); work(); tick(150); assert(m575_ui->loaded==M575_OK); message("");
    assert(label_with(m575_ui->box,"Sx********Xz"));
    assert(!label_with(m575_ui->box,synthetic_key));
    click("Replace API key");
    assert(!label_with(m575_ui->box,synthetic_key));
    assert(label_with(m575_ui->box,"Hidden input"));
    click("Cancel"); assert(!label_with(m575_ui->box,synthetic_key));
    puts("native LVGL: valid profile shown only as mask, replace never preloads key, bad record rendered without plaintext");

    unsigned before=workers;
    click("Save"); message("Saving");
    click("Save"); assert(workers==before+1&&!saves);
    tick(2700); message("still running");
    assert(label_with(m575_ui->box,"Back"));
    work(); tick(150); message("saved"); assert(saves==1);
    save_ok=false;
    click("Save"); click("Back"); assert(!m575_ui && m584_job);
    work(); tick(150); assert(!m584_job && saves==2 && !m575_ui);
    puts("native LVGL: explicit Save once, responsive while pending, and closing during save is safe");

    assert(open_model(L)); m575_close_locked(); assert(!m575_ui);
    work(); tick(150);
    assert(!m584_job && workers==deleted_workers);
    assert(!saves || saves==2);
    lua_close(L);
    return 0;
}
