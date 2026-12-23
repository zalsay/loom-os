#include <assert.h>
#include <setjmp.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>

typedef int esp_event_base_t,esp_err_t,esp_netif_t;
typedef struct { esp_netif_t *esp_netif; struct { struct { unsigned addr; } ip; } ip_info; } ip_event_got_ip_t;
typedef struct { bool nvs_enable; } wifi_init_config_t;
typedef struct {
    struct { unsigned char ssid[32],password[64]; struct { unsigned authmode; } threshold; } sta;
} wifi_config_t;
#define WIFI_INIT_CONFIG_DEFAULT() ((wifi_init_config_t){true})
enum { ESP_OK,ESP_ERR_INVALID_STATE,IP_EVENT,WIFI_EVENT,IP_EVENT_STA_GOT_IP,IP_EVENT_STA_LOST_IP,
       WIFI_EVENT_STA_DISCONNECTED,WIFI_EVENT_STA_CONNECTED,ESP_EVENT_ANY_ID,WIFI_STORAGE_RAM,
       WIFI_MODE_STA,WIFI_IF_STA,WIFI_AUTH_WPA2_PSK,WIFI_AUTH_OPEN };
static esp_netif_t sta,other;
static unsigned init,started,configs,connects,disconnects,web,reads,writes;
static bool web_fail,radio_fail,has_key=true;
static wifi_config_t current;
typedef void (*handler)(void *,esp_event_base_t,int32_t,void *);
static handler wifi,ip;
static int esp_netif_init(void) { ++init;return ESP_OK; }
static int esp_event_loop_create_default(void) { return ESP_OK; }
static esp_netif_t *esp_netif_get_handle_from_ifkey(const char *k) { assert(!strcmp(k,"WIFI_STA_DEF"));return NULL; }
static esp_netif_t *esp_netif_create_default_wifi_sta(void) { return &sta; }
static int esp_wifi_init(wifi_init_config_t *cfg) { assert(!cfg->nvs_enable);return ESP_OK; }
static int esp_wifi_set_storage(int s) { assert(s==WIFI_STORAGE_RAM);return ESP_OK; }
static int esp_wifi_set_mode(int mode) { assert(mode==WIFI_MODE_STA);return ESP_OK; }
static int esp_event_handler_instance_register(int type,int event,handler cb,void *p,void *out) {
    assert(event==ESP_EVENT_ANY_ID);
    if(type==WIFI_EVENT) wifi=cb;else ip=cb;
    return ESP_OK;
}
static int esp_wifi_start(void) { assert(wifi && ip);++started;return ESP_OK; }
static int esp_wifi_disconnect(void) { ++disconnects;return ESP_OK; }
static int esp_wifi_set_config(int mode,wifi_config_t *cfg) {
    assert(mode==WIFI_IF_STA);current=*cfg;++configs;return ESP_OK;
}
static int esp_wifi_connect(void) { ++connects;return radio_fail?-1:ESP_OK; }
static void *m575_private(size_t n) { return calloc(1,n); }
static void m575_wipe(void *p,size_t n) { memset(p,0,n); }
int loom_config_static_sta_ready(esp_netif_t *n) { assert(n==&sta);web++;return web_fail?-1:ESP_OK; }
int loom_config_static_sta_lost(void) { web=0;return ESP_OK; }
#include "radio.inc"
#define L605_STORE_PATH "synthetic-wifi"
#include "storage.inc"
static int l605_storage_ready(void) { return has_key; }
static void l605_wipe(void *p,size_t n) { m575_wipe(p,n); }
static bool l605_crypt(bool seal,const l605_network *in,l605_network *out,uint8_t *box) {
    if(seal) { ++writes;memset(box,0,L605_BOX);memcpy(box,in,sizeof *in);box[L605_BOX-1]=42;return true; }
    ++reads;
    if(box[L605_BOX-1]!=42) return false;
    memcpy(out,box,sizeof *out);
    return true;
}
typedef void *TaskHandle_t;
typedef unsigned TickType_t;
static uint32_t signals;
static int64_t now;
static void (*worker)(void *);
static unsigned launches;
static jmp_buf blocked;
static TickType_t slept;
#define portMAX_DELAY UINT32_MAX
#define pdMS_TO_TICKS(x) (x)
#define esp_timer_get_time() now
#define xTaskGetCurrentTaskHandle() ((void *)1)
#define xTaskNotify(owner,bit,mode) (signals|=(bit))
#define xTaskCreate(cb,name,stack,arg,prio,out) (worker=cb,++launches,1)
#define pdPASS 1
static int xTaskNotifyWait(unsigned in,unsigned clear,uint32_t *events,TickType_t wait) {
    slept=wait;
    longjmp(blocked,1);
}
#include "wifi.inc"
static TickType_t step(w629_state *s) {
    unsigned e=signals; signals=0;
    return w629_step(s,e);
}
static void lease(esp_netif_t *n,unsigned addr) {
    ip_event_got_ip_t evt={.esp_netif=n,.ip_info.ip.addr=addr};
    ip(NULL,IP_EVENT,IP_EVENT_STA_GOT_IP,&evt);
}
int main(void) {
    w629_state s={0};
    w629_restore(&s);
    assert(!init && !connects && loom629_wifi_status()==1);
    l605_network saved={"test-network","fixture-only"};
    assert(l605_save(&saved));
    has_key=false;w629_restore(&s);assert(!init && loom629_wifi_status()==4);
    has_key=true;
    int f=open(L605_STORE_PATH,O_WRONLY);
    assert(f>=0 && pwrite(f,"x",1,L605_BOX-1)==1 && close(f)==0);
    w629_restore(&s);assert(!init && !connects && loom629_wifi_status()==4);
    assert(l605_save(&saved));reads=writes=0;
    puts("PASS empty / unavailable / corrupted v1 record stays offline");
    w629_boot();w629_boot();assert(launches==1 && worker && !init);
    if(!setjmp(blocked)) worker(NULL);
    assert(slept>=25000 && init==1 && started==1 && connects==1 && configs==1 && !disconnects);
    assert(!strcmp((char *)current.sta.ssid,saved.ssid) && !strcmp((char *)current.sta.password,saved.password));
    assert(current.sta.threshold.authmode==WIFI_AUTH_WPA2_PSK && reads==1 && !writes && !web);
    assert(loom629_wifi_status()==2);
    s=(w629_state){.configured=true,.joining=true,.due=25000000};
    wifi(NULL,WIFI_EVENT,WIFI_EVENT_STA_CONNECTED,NULL);
    lease(&other,1);lease(&sta,0);assert(!atomic_load(&m575_lease));
    lease(&sta,1);assert(step(&s)==portMAX_DELAY && loom629_wifi_status()==0x102 && !web);
    puts("PASS first launch auto-joins without UI, only current STA IPv4 is accepted");
    w629_page(true);web_fail=true;
    assert(step(&s)==portMAX_DELAY && loom629_wifi_status()==0x102);
    web_fail=false;w629_page(true);step(&s);assert(loom629_wifi_status()==0x302);
    w629_page(false);step(&s);assert(!web && loom629_wifi_status()==0x102);
    puts("PASS settings form follows page, HTTP failure does not disable Agent connectivity");
    wifi(NULL,WIFI_EVENT,WIFI_EVENT_STA_DISCONNECTED,NULL);
    assert(step(&s)==2001 && !atomic_load(&m575_lease));
    now=1999999;step(&s);assert(connects==1);
    now=2000000;step(&s);assert(connects==2 && configs==1);
    now=s.due;step(&s);assert(disconnects==1 && s.due==now+5000000);
    radio_fail=true;
    int seconds[]={15,30,60,60};
    for(unsigned i=0;i<4;i++) {
        now=s.due;step(&s);assert(s.due==now+seconds[i]*INT64_C(1000000));
    }
    radio_fail=false;now=s.due;step(&s);
    lease(&sta,1);assert(step(&s)==portMAX_DELAY && !s.failures && !writes && reads==1);
    puts("PASS link loss, DHCP stall, backoff cap, recovery with no credential rewrites");
    assert(!w629_submit("bad","short") && w629_submit("replacement",""));
    assert(!w629_submit("race","other-pass"));
    unsigned before=connects;
    w629_restore(&s);assert(connects==before);
    step(&s);
    assert(connects==before+1 && !strcmp((char *)current.sta.ssid,"replacement") &&
           current.sta.threshold.authmode==WIFI_AUTH_OPEN && !current.sta.password[0]);
    assert(started==1 && configs==2 && !atomic_load(&w629_request) && !writes);
    lease(&sta,1);step(&s);assert(loom629_wifi_status()==0x103);
    puts("PASS manual override wins during boot, single driver and no stale password");
    unsigned old=disconnects;
    ip(NULL,IP_EVENT,IP_EVENT_STA_LOST_IP,NULL);
    assert(step(&s)==2001 && disconnects==old+1);
    now=s.due;step(&s);
    assert(connects==before+2 && configs==2 && !writes);
    puts("PASS DHCP loss releases the association and rejoins the latest network");
}
