#define LOOM575_HOST 1
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

typedef int esp_err_t, esp_event_base_t, esp_netif_t;
typedef struct { esp_netif_t *esp_netif; } ip_event_got_ip_t;
typedef struct { bool nvs_enable; } wifi_init_config_t;
typedef struct {
    struct { unsigned char ssid[32],password[64]; struct { unsigned authmode; } threshold; } sta;
} wifi_config_t;
#define WIFI_INIT_CONFIG_DEFAULT() ((wifi_init_config_t){true})
enum {
 ESP_OK=0,ESP_ERR_INVALID_STATE=5,
 IP_EVENT=10,WIFI_EVENT=11,IP_EVENT_STA_GOT_IP=12,
 IP_EVENT_STA_LOST_IP=13,WIFI_EVENT_STA_DISCONNECTED=14,
 ESP_EVENT_ANY_ID=15,WIFI_STORAGE_RAM=16,WIFI_MODE_STA=17,WIFI_IF_STA=18,
 WIFI_AUTH_WPA2_PSK=19,WIFI_AUTH_OPEN=20
};
static unsigned init,start,reset,config,connect,listener_out,listener_down;
static bool other,fail_static;
static void *p;
static esp_netif_t sta,foreign;
static void (*ip)(void *,esp_event_base_t,int32_t,void *);
static void (*wf)(void *,esp_event_base_t,int32_t,void *);

static esp_err_t esp_netif_init(void) { init++; return ESP_OK; }
static esp_err_t esp_event_loop_create_default(void) { return ESP_OK; }
static esp_netif_t *esp_netif_get_handle_from_ifkey(const char *key) {
    assert(!strcmp(key,"WIFI_STA_DEF")); return other?&foreign:NULL;
}
static esp_netif_t *esp_netif_create_default_wifi_sta(void) { assert(!other); return &sta; }
static esp_err_t esp_wifi_init(const wifi_init_config_t *arg) { assert(!arg->nvs_enable); return ESP_OK; }
static esp_err_t esp_wifi_set_storage(int type) { assert(type==WIFI_STORAGE_RAM); return ESP_OK; }
static esp_err_t esp_wifi_set_mode(int mode) { assert(mode==WIFI_MODE_STA); return ESP_OK; }
static esp_err_t esp_event_handler_instance_register(esp_event_base_t base,int32_t event,
                  void (*handler)(void *,esp_event_base_t,int32_t,void *),void *arg,void *data) {
    assert(!arg && !data);
    if(base==IP_EVENT) { assert(event==ESP_EVENT_ANY_ID); ip=handler; }
    else { assert(base==WIFI_EVENT && event==WIFI_EVENT_STA_DISCONNECTED); wf=handler; }
    return ESP_OK;
}
static esp_err_t esp_wifi_start(void) { assert(wf && ip); ++start; return ESP_OK; }
static esp_err_t esp_wifi_disconnect(void) { ++reset; return ESP_OK; }
static esp_err_t esp_wifi_set_config(int ifx,const wifi_config_t *arg) {
    assert(ifx==WIFI_IF_STA && arg==p && !memcmp(arg->sta.ssid,"test-network",12));
    if(!config) {
        assert(!memcmp(arg->sta.password,"fixture-only",12) && arg->sta.threshold.authmode==WIFI_AUTH_WPA2_PSK);
    } else assert(!arg->sta.password[0] && arg->sta.threshold.authmode==WIFI_AUTH_OPEN);
    ++config;
    return ESP_OK;
}
static esp_err_t esp_wifi_connect(void) { ++connect; return ESP_OK; }
static void *m575_private(size_t n) {
    assert(n==sizeof(wifi_config_t) && !p);
    return p=calloc(1,n);
}
static void m575_wipe(void *q,size_t n) { memset(q,0,n); }
static void verify_free(void *q) {
    assert(q==p);
    for(size_t i=0;i<sizeof(wifi_config_t);i++) assert(!((unsigned char *)q)[i]);
    free(q);
    p=NULL;
}
esp_err_t loom_config_static_sta_ready(esp_netif_t *n) {
    assert(n==&sta);
    listener_out++;
    return fail_static ? ESP_ERR_INVALID_STATE:ESP_OK;
}
esp_err_t loom_config_static_sta_lost(void) { ++listener_down; return ESP_OK; }
#define free verify_free
#include "sta_575.inc"
#undef free

int main(void) {
    assert(!init && !start && !connect && !atomic_load(&m575_lease));
    assert(!m575_connect("test-network","too"));
    assert(!init && !connect);
    other=true;
    assert(!m575_connect("test-network","fixture-only") && init==1 && !config && !connect);
    other=false;
    m575_failed=false; /* fresh boot fixture, not automatic retry */
    assert(m575_connect("test-network","fixture-only") &&
           init==2 && start==1 && config==1 && connect==1 && reset==1);
    assert(!p && !listener_out && !atomic_load(&m575_lease));
    ip_event_got_ip_t e={.esp_netif=&foreign};
    ip(0,IP_EVENT,IP_EVENT_STA_GOT_IP,&e);
    assert(!listener_out);
    e.esp_netif=&sta;
    fail_static=true;
    ip(0,IP_EVENT,IP_EVENT_STA_GOT_IP,&e);
    assert(listener_out==1 && !atomic_load(&m575_lease));
    fail_static=false;
    ip(0,IP_EVENT,IP_EVENT_STA_GOT_IP,&e);
    assert(listener_out==2 && atomic_load(&m575_lease));
    wf(0,WIFI_EVENT,WIFI_EVENT_STA_DISCONNECTED,0);
    assert(!atomic_load(&m575_lease) && listener_down==1 && connect==1);
    assert(m575_connect("test-network","") && connect==2 && start==1 && config==2);
    ip(0,IP_EVENT,IP_EVENT_STA_LOST_IP,0);
    assert(!atomic_load(&m575_lease) && listener_down==2 && !p);
}
