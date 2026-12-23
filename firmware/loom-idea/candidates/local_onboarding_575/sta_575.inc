#ifndef LOOM575_HOST
#include "esp_event.h"
#include "esp_netif.h"
#include "esp_wifi.h"
#endif
#include <stdatomic.h>

esp_err_t loom_config_static_sta_ready(esp_netif_t *);
esp_err_t loom_config_static_sta_lost(void);

static esp_netif_t *m575_station;
static _Atomic bool m575_lease;
static bool m575_started, m575_failed;
static void m575_event(void *unused,esp_event_base_t base,int32_t kind,void *data) {
    (void)unused;
    if(base==IP_EVENT && kind==IP_EVENT_STA_GOT_IP && data &&
            ((ip_event_got_ip_t *)data)->esp_netif==m575_station) {
        atomic_store(&m575_lease,loom_config_static_sta_ready(m575_station)==ESP_OK);
    } else if((base==IP_EVENT && kind==IP_EVENT_STA_LOST_IP) ||
              (base==WIFI_EVENT && kind==WIFI_EVENT_STA_DISCONNECTED)) {
        atomic_store(&m575_lease,false);
        (void)loom_config_static_sta_lost();
    }
}

static bool m575_wifi_init(void) {
    if(m575_started) return true;
    if(m575_failed) return false;
    m575_failed=true; /* Explicit one-time STA initialization, no side-effecting retries. */
    esp_err_t err=esp_netif_init();
    if(err!=ESP_OK && err!=ESP_ERR_INVALID_STATE) return false;
    err=esp_event_loop_create_default();
    if(err!=ESP_OK && err!=ESP_ERR_INVALID_STATE) return false;
    if(esp_netif_get_handle_from_ifkey("WIFI_STA_DEF")) return false;
    m575_station=esp_netif_create_default_wifi_sta();
    if(!m575_station) return false;
    wifi_init_config_t init=WIFI_INIT_CONFIG_DEFAULT();
    init.nvs_enable=false;
    if(esp_wifi_init(&init)!=ESP_OK) return false;
    if(esp_wifi_set_storage(WIFI_STORAGE_RAM)!=ESP_OK ||
       esp_wifi_set_mode(WIFI_MODE_STA)!=ESP_OK ||
       esp_event_handler_instance_register(WIFI_EVENT,WIFI_EVENT_STA_DISCONNECTED,m575_event,NULL,NULL)!=ESP_OK ||
       esp_event_handler_instance_register(IP_EVENT,ESP_EVENT_ANY_ID,m575_event,NULL,NULL)!=ESP_OK ||
       esp_wifi_start()!=ESP_OK) return false;
    m575_failed=false;
    return m575_started=true;
}

static bool m575_connect(const char *ssid,const char *password) {
    if(!ssid || !password) return false;
    const size_t n=strnlen(ssid,33), k=strnlen(password,64);
    if(!n || n>32 || k==64 || (k>0 && k<8)) return false;
    if(!m575_wifi_init()) return false;
    wifi_config_t *cfg=m575_private(sizeof *cfg);
    if(!cfg) return false;
    memcpy(cfg->sta.ssid,ssid,n);
    memcpy(cfg->sta.password,password,k);
    cfg->sta.threshold.authmode=k ? WIFI_AUTH_WPA2_PSK:WIFI_AUTH_OPEN;
    atomic_store(&m575_lease,false);
    (void)esp_wifi_disconnect();
    esp_err_t rc=esp_wifi_set_config(WIFI_IF_STA,cfg);
    m575_wipe(cfg,sizeof *cfg);
    free(cfg);
    return rc==ESP_OK && esp_wifi_connect()==ESP_OK;
}
