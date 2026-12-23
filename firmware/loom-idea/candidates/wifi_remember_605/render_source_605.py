"""Generate the native Wi-Fi remembering variant of the validated LoomUI C overlay."""
from pathlib import Path
from hashlib import sha256
import sys

AT=Path(__file__).resolve().parent
sys.path.insert(0,str(AT.with_name("loom_setup_theme_603")))
from link_603 import exact, native_source, once

C603="04ae24ee151660eded98053ccc1fc510fab58fb643914156be1b01c7b2064c7f"
STA575="27c64f249260e01d81eb147ef77ffaa3a48e53bb914b5a904e803cec8084c090"

def render(elf594):
    c, resources, theme=native_source(elf594)
    assert sha256(c.encode()).hexdigest()==C603
    sta=exact(AT.with_name("local_onboarding_575")/"sta_575.inc",STA575).decode()
    sta=once(sta,"static _Atomic bool m575_lease;","static _Atomic bool m575_lease;\nstatic atomic_uint l605_associations;")
    sta=once(sta,"    if(base==IP_EVENT && kind==IP_EVENT_STA_GOT_IP && data &&",
                 "    if(base==WIFI_EVENT && kind==WIFI_EVENT_STA_CONNECTED) atomic_fetch_add(&l605_associations,1);\n    if(base==IP_EVENT && kind==IP_EVENT_STA_GOT_IP && data &&")
    sta=once(sta,"esp_event_handler_instance_register(WIFI_EVENT,WIFI_EVENT_STA_DISCONNECTED,",
                 "esp_event_handler_instance_register(WIFI_EVENT,ESP_EVENT_ANY_ID,")
    c=once(c,'#include "sta_575.inc"',sta)
    c=once(c,"#include <stdlib.h>","#include <stdlib.h>\n#include <stdio.h>")
    c=once(c,"\n/* LOOM CANDIDATE END */","") if "\n/* LOOM CANDIDATE END */" in c else c
    p=(AT/"wifi_profile_605.inc").read_text()
    k=(AT/"wifi_crypto_605.inc").read_text()
    c=once(c,"enum { M584_WAIT_MS=2500,",p+"\n#ifndef LOOM584_HOST\n"+k+"\n#endif\nenum { M584_WAIT_MS=2500,")
    c=once(c,"    bool saving;\n    int result;\n    m575_profile_t profile;",
              "    uint8_t operation;\n    int result;\n    union { m575_profile_t profile; l605_network network; };")
    c=once(c,"    lv_obj_t *box,*fields,*status,*value_label;",
              "    lv_obj_t *box,*fields,*status,*value_label,*wifi_note;\n    bool wifi_new;")
    c=once(c,"static void m575_do(void *);","static void m575_do(void *);\nstatic void l605_note(const char *);")
    c=once(c,'''    if(job->saving)
        job->result=m575_save(&job->profile);
    else
        job->result=m575_load(&job->profile);''',
'''    switch(job->operation) {
        case 1: job->result=m575_save(&job->profile); break;
        case 2: job->result=l605_load(&job->network); break;
        case 3: job->result=l605_save(&job->network); break;
        default: job->result=m575_load(&job->profile); break;
    }''')
    c=once(c,"    bool attached=u && u->storage==job && s_resident_launcher.admitted;",
'''    bool attached=u && u->storage==job && s_resident_launcher.admitted;
    const bool saving=job->operation&1;
    const bool wifi=job->operation>=2;''')
    c=once(c,"if(job->saving) {","if(saving) {")
    c=once(c,'lv_label_set_text(u->status,"Save still running. Do not retry.");',
              'if(wifi) l605_note("Wi-Fi save still running.");\n                else lv_label_set_text(u->status,"Save still running. Do not retry.");')
    c=once(c,'''                u->loaded=M575_UNAVAILABLE;
                m575_page("Loading timed out. Back is available.");''',
'''                u->loaded=M575_UNAVAILABLE;
                m575_page(wifi?"Could not read saved Wi-Fi.":"Loading timed out. Back is available.");''')
    c=once(c,'''    const bool saving=job->saving;
    if(attached) {
        u->storage=NULL;
        if(job->saving) message=job->result ? "Model profile saved." : "Could not save model profile.";
        else {
            u->loaded=job->result;
            if(u->loaded==M575_OK) u->form=job->profile;
            message=m584_load_message(u->loaded);
        }
    }''',
'''    if(attached) {
        u->storage=NULL;
        if(saving) {
            message=job->result?"Model profile saved.":"Could not save model profile.";
            if(wifi) {
                if(job->result && !strcmp(u->ssid,job->network.ssid) && !strcmp(u->pass,job->network.password)) u->wifi_new=false;
                message=job->result?"Saved. Connect to use this network.":"Connected. Network was not saved.";
            }
        } else {
            u->loaded=job->result;
            if(wifi) {
                if(job->result==L605_LOADED) {
                    memcpy(u->ssid,job->network.ssid,sizeof u->ssid);
                    memcpy(u->pass,job->network.password,sizeof u->pass);
                    u->wifi_new=false;
                }
                message=NULL;
            } else {
                if(u->loaded==M575_OK) u->form=job->profile;
                message=m584_load_message(u->loaded);
            }
        }
    }''')
    c=once(c,"        if(saving) lv_label_set_text(u->status,message);",
              "        if(saving) { if(wifi) l605_note(message); else lv_label_set_text(u->status,message); }")
    c=once(c,"static bool m584_queue_storage(m575_ui_t *u,bool saving) {",
              "static bool m584_queue(m575_ui_t *u,unsigned op,const l605_network *network) {")
    c=once(c,'''    job->saving=saving;
    if(saving) job->profile=u->form;
    m584_job=u->storage=job;
    u->save_warned=false;
    u->storage_started=lv_tick_get();''',
'''    job->operation=op;
    if(op==1) job->profile=u->form;
    if(op==3) {
        job->network=*network;
        u=m575_ui;
        if(u && (u->page!=M575_WIFI || u->edit)) u=NULL;
    }
    m584_job=job;
    if(u) {
        u->storage=job;
        u->save_warned=false;
        u->storage_started=lv_tick_get();
    }''')
    c=once(c,"    m584_job=u->storage=NULL;","    m584_job=NULL;\n    if(u) u->storage=NULL;")
    c=once(c,"static size_t m575_cap", (AT/"wifi_watch_605.inc").read_text()+"\nstatic size_t m575_cap")
    c=once(c,"    u->status=NULL;\n}","    u->status=u->wifi_note=NULL;\n}")
    c=once(c,"    bool editable=wifi || (u->loaded!=M584_LOADING && u->loaded!=M575_UNAVAILABLE);",
              "    bool editable=u->loaded!=M584_LOADING && (wifi || u->loaded!=M575_UNAVAILABLE);")
    c=once(c,'            m603_meta(o,171,384,"Connect lasts until reboot. No hotspot.");',
'''            u->wifi_note=m603_meta(o,171,384,u->loaded==L605_NO_PROTECTION?
                "Protected Wi-Fi storage unavailable.":u->loaded==L605_INVALID?
                "Cannot read saved Wi-Fi. Enter it again.":u->wifi_new?
                "Remembers after a successful connection.":"Saved. Connect to use this network.");''')
    c=once(c,"    if(u->edit==M575_ENDPOINT && strcmp(dest,u->value))",
'''    if(u->edit==M575_SSID && strcmp(dest,u->value)) {
        m575_wipe(u->pass,sizeof u->pass);
        u->wifi_new=true;
    }
    if(u->edit==M575_PASS && strcmp(dest,u->value)) u->wifi_new=true;
    if(u->edit==M575_ENDPOINT && strcmp(dest,u->value))''')
    c=once(c,"    if(u->page==M575_MODEL && u->storage) return;",
              "    if(u->storage && (u->page==M575_MODEL || u->loaded==M584_LOADING)) return;")
    c=once(c,"        bool sent=m575_connect(u->ssid,u->pass);\n        m575_wipe(u->pass,sizeof u->pass);",
              "        if(l605_pending) { l605_note(\"Wait for the current connection.\"); return; }\n        bool sent=l605_connect_page(u);")
    c=once(c,"m584_queue_storage(u,true)","m584_queue(u,1,NULL)")
    c=once(c,'''    if(page==M575_MODEL) {
        u->loaded=M584_LOADING;
        strcpy(u->form.endpoint,m575_endpoints[M575_OPENAI]);
    }''',
'''    u->loaded=M584_LOADING;
    if(page==M575_MODEL) strcpy(u->form.endpoint,m575_endpoints[M575_OPENAI]);
    else u->wifi_new=true;''')
    c=once(c,'''    m575_page(page==M575_WIFI ? NULL : "Loading model settings...");
    if(page==M575_MODEL && !m584_queue_storage(u,false)) {
        u->loaded=M575_UNAVAILABLE;
        lv_label_set_text(u->status,"Storage busy or unavailable. Back is available.");
    }''',
'''    m575_page(page==M575_WIFI?"Loading saved Wi-Fi...":"Loading model settings...");
    if(!m584_queue(u,page==M575_WIFI?2:0,NULL)) {
        u->loaded=M575_UNAVAILABLE;
        m575_page("Storage busy or unavailable. Back is available.");
    }''')
    return c,resources,theme
