#include "lvgl.h"
#include <stdlib.h>
#include <string.h>
#include "model_profile_575.inc"
#include "model_store_575.inc"
#include "sta_575.inc"

enum { M575_WIFI, M575_MODEL, M575_SSID, M575_PASS, M575_ENDPOINT, M575_NAME, M575_KEY };
enum { M575_EXIT=-1, M575_SAVE=20, M575_PROV, M575_DEPTH, M575_EDIT_BACK };
typedef struct {
    unsigned page,edit;
    m575_profile_t form;
    char ssid[33], pass[64], value[193];
    lv_obj_t *box,*status,*value_label;
    lv_timer_t *timer;
    int loaded,pending;
} m575_ui_t;
static m575_ui_t *m575_ui;
static void m575_page(const char *message);
static void m575_entry(void);
static void m575_action(lv_event_t *);
static void m575_do(void *);
static size_t m575_cap(unsigned field) {
    return field==M575_SSID ? 32 : field==M575_PASS ? 63 :
        field==M575_ENDPOINT ? 128 : field==M575_NAME ? 64 : 192;
}
static bool m575_sensitive(unsigned field) { return field==M575_PASS || field==M575_KEY; }
static void m575_text(int x,int y,const char *text) {
    lv_obj_t *label=lv_label_create(m575_ui->box);
    lv_obj_set_width(label,448-x);
    lv_obj_set_pos(label,x,y);
    lv_label_set_text(label,text);
}
static void m575_button(int x,int y,int w,const char *text,int op) {
    lv_obj_t *b=lv_button_create(m575_ui->box), *label=lv_label_create(b);
    lv_obj_set_pos(b,x,y);
    lv_obj_set_size(b,w,50);
    lv_label_set_text(label,text);
    lv_obj_center(label);
    lv_obj_add_event_cb(b,m575_action,LV_EVENT_CLICKED,(void *)(intptr_t)op);
}
static void m575_update_address(lv_timer_t *t) {
    (void)t;
    m575_ui_t *u=m575_ui;
    if(!u || u->page!=M575_WIFI || u->edit || !u->status) return;
    if(!atomic_load(&m575_lease)) return;
    esp_netif_ip_info_t ip;
    if(m575_station && esp_netif_get_ip_info(m575_station,&ip)==ESP_OK && ip.ip.addr)
        lv_label_set_text_fmt(u->status,"http://" IPSTR "/loom/config",IP2STR(&ip.ip));
}
static void m575_deleted(lv_event_t *e) {
    (void)e;
    m575_ui_t *u=m575_ui;
    m575_ui=NULL;
    if(u) {
        (void)lv_async_call_cancel(m575_do,u);
        if(u->timer) lv_timer_delete(u->timer);
        m575_wipe(u,sizeof *u);
        free(u);
    }
}
static void m575_page(const char *message) {
    m575_ui_t *u=m575_ui;
    u->edit=0;
    m575_wipe(u->value,sizeof u->value);
    lv_obj_clean(u->box);
    u->status=NULL;
    m575_text(20,12,u->page==M575_WIFI ? "Wi-Fi setup" : "AI Model");
    m575_button(20,408,110,"Back",M575_EXIT);
    if(u->page==M575_WIFI) {
        m575_text(20,62,u->ssid[0]?u->ssid:"Network name (SSID)");
        m575_button(20,112,170,"Edit SSID",M575_SSID);
        m575_button(20,178,224,"Wi-Fi password",M575_PASS);
        m575_text(20,246,"Connect lasts until reboot. No hotspot.");
        m575_button(268,408,180,"Connect",M575_SAVE);
    } else {
        m575_button(20,54,200,m575_providers[u->form.provider],M575_PROV);
        m575_text(20,116,u->form.endpoint[0]?u->form.endpoint:"Add HTTPS provider address");
        m575_button(20,158,180,"Edit address",M575_ENDPOINT);
        m575_button(238,158,210,"Edit model",M575_NAME);
        m575_text(20,218,u->form.model[0]?u->form.model:"No model selected");
        if(m575_reasoning(u->form.provider,u->form.model))
            m575_button(20,255,190,m575_depths[u->form.effort],M575_DEPTH);
        else m575_text(20,268,"Thinking depth: provider default");
        char mask[13];
        m575_key_mask(u->form.key,mask);
        m575_text(20,322,mask[0]?mask:"No API key");
        m575_wipe(mask,sizeof mask);
        m575_button(238,303,210,"Replace API key",M575_KEY);
        m575_button(268,408,180,"Save",M575_SAVE);
    }
    u->status=lv_label_create(u->box);
    lv_obj_set_width(u->status,435);
    lv_obj_set_pos(u->status,20,366);
    lv_label_set_text(u->status,message?message:"");
    m575_update_address(NULL);
}
static void m575_persist_edit(void) {
    m575_ui_t *u=m575_ui;
    char *dest=u->edit==M575_SSID ? u->ssid : u->edit==M575_PASS ? u->pass :
               u->edit==M575_ENDPOINT ? u->form.endpoint : u->edit==M575_NAME ? u->form.model : u->form.key;
    if(u->edit==M575_ENDPOINT && strcmp(dest,u->value)) m575_wipe(u->form.key,sizeof u->form.key);
    const size_t capacity=m575_cap(u->edit)+1;
    const size_t len=strnlen(u->value,capacity);
    if(len>=capacity) return;
    m575_wipe(dest,capacity);
    memcpy(dest,u->value,len);
    if(!m575_reasoning(u->form.provider,u->form.model)) u->form.effort=M575_DEFAULT;
    m575_page(NULL);
}
static void m575_queue(int op) {
    m575_ui_t *u=m575_ui;
    if(u && !u->pending && s_resident_launcher.admitted) {
        u->pending=op;
        if(lv_async_call(m575_do,u)!=LV_RESULT_OK) u->pending=0;
    }
}
static void m575_key_event(lv_event_t *e) {
    m575_ui_t *u=m575_ui;
    lv_obj_t *kb=lv_event_get_target(e);
    if(!u || !u->edit || !s_resident_launcher.admitted) return;
    lv_event_code_t code=lv_event_get_code(e);
    if(code==LV_EVENT_READY) return m575_queue(M575_EDIT_BACK+1);
    if(code==LV_EVENT_CANCEL) return m575_queue(M575_EDIT_BACK);
    if(code!=LV_EVENT_VALUE_CHANGED) return;
    const char *c=lv_buttonmatrix_get_button_text(kb,lv_buttonmatrix_get_selected_button(kb));
    if(!c) return;
    size_t n=strlen(u->value);
    if(!strcmp(c,LV_SYMBOL_BACKSPACE) && n) u->value[--n]=0;
    else if(c[0]>=' ' && c[0]<='~' && !c[1] && n<m575_cap(u->edit)) u->value[n++]=c[0];
    if(m575_sensitive(u->edit))
        lv_label_set_text_fmt(u->value_label,"Hidden input: %u characters",(unsigned)n);
    else lv_label_set_text(u->value_label,u->value);
}
static void m575_entry(void) {
    m575_ui_t *u=m575_ui;
    lv_obj_clean(u->box);
    u->status=NULL;
    lv_obj_t *label=lv_label_create(u->box);
    u->value_label=label;
    lv_obj_set_width(label,434);
    lv_obj_set_pos(label,20,65);
    lv_label_set_text(label,m575_sensitive(u->edit)?"Hidden input":u->value);
    m575_text(20,15,u->edit==M575_KEY?"Replace API key":u->edit==M575_PASS?"Wi-Fi password":
        u->edit==M575_SSID?"Network name":u->edit==M575_ENDPOINT?"HTTPS address":"Model name");
    m575_button(20,157,142,"Cancel",M575_EDIT_BACK);
    m575_button(300,157,146,"Done",M575_EDIT_BACK+1);
    lv_obj_t *kb=lv_keyboard_create(u->box);
    lv_obj_set_size(kb,lv_pct(100),234);
    lv_obj_align(kb,LV_ALIGN_BOTTOM_MID,0,0);
    lv_keyboard_set_popovers(kb,false);
    /* No textarea or clipboard is attached. Secret keystrokes go only to a
       temporary PSRAM buffer; the label sees a count, never the actual text. */
    /* Read selected text before the stock callback can change the key map. */
    lv_obj_add_event_cb(kb,m575_key_event,LV_EVENT_VALUE_CHANGED|LV_EVENT_PREPROCESS,NULL);
    lv_obj_add_event_cb(kb,m575_key_event,LV_EVENT_READY,NULL);
    lv_obj_add_event_cb(kb,m575_key_event,LV_EVENT_CANCEL,NULL);
}
static void m575_action(lv_event_t *e) {
    m575_queue((int)(intptr_t)lv_event_get_user_data(e));
}
static void m575_do(void *arg) {
    m575_ui_t *u=m575_ui;
    if(!u || u!=arg) return;
    int op=u->pending;
    u->pending=0;
    if(!s_resident_launcher.admitted) return;
    if(op==M575_EXIT) return lv_obj_delete(u->box);
    if(op==M575_EDIT_BACK) return m575_page(NULL);
    if(op==M575_EDIT_BACK+1) return m575_persist_edit();
    if(op==M575_PROV) {
        u->form.provider=(u->form.provider+1)%M575_PROVIDER_COUNT;
        memset(u->form.endpoint,0,sizeof u->form.endpoint);
        strcpy(u->form.endpoint,m575_endpoints[u->form.provider]);
        u->form.effort=M575_DEFAULT;
        m575_wipe(u->form.key,sizeof u->form.key);
        return m575_page("Provider changed. Enter its API key.");
    }
    if(op==M575_DEPTH && m575_reasoning(u->form.provider,u->form.model)) {
        u->form.effort=(u->form.effort+1)%M575_EFFORT_COUNT;
        return m575_page(NULL);
    }
    if(op==M575_SAVE && u->page==M575_WIFI) {
        bool sent=m575_connect(u->ssid,u->pass);
        m575_wipe(u->pass,sizeof u->pass);
        return m575_page(sent?"Joining Wi-Fi...":"Could not connect. Check Wi-Fi input.");
    }
    if(op==M575_SAVE && u->page==M575_MODEL) {
        if(u->loaded==M575_UNAVAILABLE) return m575_page("Secure device storage unavailable.");
        if(!m575_profile_valid(&u->form)) return m575_page("Check HTTPS address, model and API key.");
        return m575_page(m575_save(&u->form)?"Model profile saved.":"Could not save model profile.");
    }
    if(op>=M575_SSID && op<=M575_KEY) {
        m575_wipe(u->value,sizeof u->value);
        if(op==M575_SSID) strcpy(u->value,u->ssid);
        if(op==M575_ENDPOINT) strcpy(u->value,u->form.endpoint);
        if(op==M575_NAME) strcpy(u->value,u->form.model);
        u->edit=(unsigned)op;
        return m575_entry();
    }
}
static int m575_lua_settings(lua_State *vm) {
    if(!l565_owner(vm)) return luaL_error(vm,"Launcher not admitted");
    int page=(int)luaL_checkinteger(vm,1);
    if((page!=M575_WIFI && page!=M575_MODEL) || m575_ui) { lua_pushboolean(vm,0); return 1; }
    m575_ui_t *u=m575_private(sizeof *u);
    if(!u) { lua_pushboolean(vm,0); return 1; }
    m575_ui=u;
    u->page=(unsigned)page;
    if(page==M575_MODEL) {
        u->loaded=m575_probe_crypto() ? m575_load(&u->form) : M575_UNAVAILABLE;
        if(u->loaded!=M575_OK) strcpy(u->form.endpoint,m575_endpoints[M575_OPENAI]);
    }
    u->box=lv_obj_create(lv_layer_top());
    lv_obj_set_size(u->box,lv_pct(100),lv_pct(100));
    lv_obj_set_pos(u->box,0,0);
    lv_obj_set_style_pad_all(u->box,0,0);
    lv_obj_set_style_radius(u->box,0,0);
    lv_obj_set_style_bg_opa(u->box,LV_OPA_COVER,0);
    lv_obj_set_style_bg_color(u->box,lv_color_hex(0x131c24),0);
    lv_obj_set_style_text_color(u->box,lv_color_white(),0);
    lv_obj_clear_flag(u->box,LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_add_event_cb(u->box,m575_deleted,LV_EVENT_DELETE,NULL);
    if(page==M575_WIFI) u->timer=lv_timer_create(m575_update_address,700,NULL);
    m575_page(page==M575_WIFI ? NULL : u->loaded==M575_UNAVAILABLE ? "Protected storage unavailable." :
        u->loaded==M575_BAD ? "Could not read saved profile." : "Protected storage ready.");
    lua_pushboolean(vm,1);
    return 1;
}

/* Called by the existing display-owner handoff while its LVGL lock is held. */
static void m575_close_locked(void) {
    if(m575_ui) lv_obj_delete(m575_ui->box);
}
