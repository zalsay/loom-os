/* One owner for the STA driver. Boot reads NAND once. Reconnects use the
 * driver's RAM configuration. Only the existing Connect watcher may save. */
static _Atomic(l605_network *) w629_request;
static atomic_bool w629_web_requested,w629_web_ready,w629_manual_ok;
static atomic_uint w629_before_manual;
static atomic_uint w629_origin; /* 0 starting, 1 no record, 2 saved, 3 manual, 4 unavailable */
static atomic_bool w629_started;
static _Atomic(TaskHandle_t) w629_task;

enum { W629_LINK=1, W629_MANUAL=2, W629_PAGE=4, W629_LOST_IP=8 };
static void w629_signal(unsigned bit) {
    TaskHandle_t owner=atomic_load(&w629_task);
    if(owner) xTaskNotify(owner,bit,eSetBits);
}

static void w629_event(void *unused,esp_event_base_t base,int32_t kind,void *data) {
    (void)unused;
    if(base==WIFI_EVENT && kind==WIFI_EVENT_STA_CONNECTED) {
        atomic_fetch_add(&l605_associations,1);
    } else if(base==IP_EVENT && kind==IP_EVENT_STA_GOT_IP && data &&
              ((ip_event_got_ip_t *)data)->esp_netif==m575_station &&
              ((ip_event_got_ip_t *)data)->ip_info.ip.addr) {
        atomic_store(&m575_lease,true);
        w629_signal(W629_LINK);
    } else if((base==WIFI_EVENT && kind==WIFI_EVENT_STA_DISCONNECTED) ||
              (base==IP_EVENT && kind==IP_EVENT_STA_LOST_IP)) {
        bool had_ip=atomic_exchange(&m575_lease,false);
        atomic_store(&w629_web_ready,false);
        w629_signal(W629_LINK | ((had_ip && base==IP_EVENT)?W629_LOST_IP:0));
    }
}

static void w629_page(bool open) {
    atomic_store(&w629_web_requested,open);
    w629_signal(W629_PAGE);
}

/* Keep the unauthenticated development form off the network on unattended
 * boot. A listener failure must not turn a working IP lease into "offline". */
static void w629_web(void) {
    bool wanted=atomic_load(&w629_web_requested) && atomic_load(&m575_lease);
    bool ready=false;
    if(wanted) ready=loom_config_static_sta_ready(m575_station)==ESP_OK;
    else (void)loom_config_static_sta_lost();
    atomic_store(&w629_web_ready,ready);
}

static bool w629_submit(const char *ssid,const char *password) {
    if(!atomic_load(&w629_started) || !ssid || !password ||
       strnlen(ssid,33)>=33 || strnlen(password,64)>=64) return false;
    l605_network *n=m575_private(sizeof *n);
    if(!n) return false;
    strcpy(n->ssid,ssid);
    strcpy(n->password,password);
    l605_network *empty=NULL;
    if(!l605_valid(n) || !atomic_compare_exchange_strong(&w629_request,&empty,n)) {
        m575_wipe(n,sizeof *n);
        free(n);
        return false;
    }
    w629_signal(W629_MANUAL);
    return true;
}

typedef struct {
    unsigned failures;
    bool configured,joining;
    int64_t due;
} w629_state;

static void w629_backoff(w629_state *s) {
    static const unsigned seconds[]={2,5,15,30,60};
    s->due=esp_timer_get_time()+INT64_C(1000000)*seconds[s->failures];
    if(s->failures+1<sizeof seconds/sizeof *seconds) ++s->failures;
    s->joining=false;
}
static void w629_sent(w629_state *s,bool sent) {
    if(!sent) { w629_backoff(s); return; }
    s->joining=true;
    s->due=esp_timer_get_time()+INT64_C(25000000);
}
static void w629_apply(w629_state *s,const l605_network *profile,bool manual) {
    *s=(w629_state){0};
    atomic_store(&w629_origin,manual?3:2);
    atomic_store(&m575_lease,false);
    w629_web();
    if(manual) atomic_store(&w629_before_manual,atomic_load(&l605_associations));
    bool sent=m575_connect(profile->ssid,profile->password,&s->configured);
    if(manual) atomic_store(&w629_manual_ok,s->configured);
    if(s->configured) w629_sent(s,sent);
    else atomic_store(&w629_origin,4);
}

/* Work received while the saved record is being decrypted takes priority. */
static void w629_restore(w629_state *s) {
    l605_network profile={0};
    int status=l605_load(&profile);
    if(!atomic_load(&w629_request)) {
        if(status==L605_LOADED && l605_valid(&profile)) w629_apply(s,&profile,false);
        else atomic_store(&w629_origin,status==L605_EMPTY?1:4);
    }
    m575_wipe(&profile,sizeof profile);
}

static TickType_t w629_step(w629_state *s,uint32_t events) {
    l605_network *manual=atomic_load(&w629_request);
    if(manual) {
        w629_apply(s,manual,true);
        m575_wipe(manual,sizeof *manual);
        atomic_store(&w629_request,NULL);
        free(manual);
    } else if(events & (W629_LINK|W629_PAGE)) {
        w629_web();
        if(atomic_load(&m575_lease)) {
            s->joining=false;
            s->due=0;
            s->failures=0;
        } else if((events&W629_LINK) && s->configured && (s->joining || !s->due)) {
            /* DHCP can expire while the radio is still associated. A new
             * connect on an associated station would not restart DHCP. */
            if(events&W629_LOST_IP) (void)esp_wifi_disconnect();
            w629_backoff(s);
        }
    }
    if(!s->configured || !s->due || atomic_load(&m575_lease)) return portMAX_DELAY;
    if(esp_timer_get_time()>=s->due) {
        if(s->joining) {
            /* Includes a stalled DHCP exchange. Wait before the next attempt. */
            (void)esp_wifi_disconnect();
            w629_backoff(s);
        } else w629_sent(s,esp_wifi_connect()==ESP_OK);
    }
    int64_t left=s->due-esp_timer_get_time();
    return left<=0?1:pdMS_TO_TICKS((uint32_t)(left/1000))+1;
}

static void w629_worker(void *unused) {
    (void)unused;
    atomic_store(&w629_task,xTaskGetCurrentTaskHandle());
    w629_state state={0};
    w629_restore(&state);
    uint32_t events=0;
    for(;;) {
        TickType_t wait=w629_step(&state,events);
        events=0;
        (void)xTaskNotifyWait(0,UINT32_MAX,&events,wait);
    }
}

static void w629_boot(void) {
    if(atomic_exchange(&w629_started,true)) return;
    if(xTaskCreate(w629_worker,"loom_wifi",6144,NULL,tskIDLE_PRIORITY+1,NULL)!=pdPASS) {
        atomic_store(&w629_started,false);
        atomic_store(&w629_origin,4);
    }
}

/* Read-only boot verification: no SSID, address, passphrase or setter. */
uint32_t loom629_wifi_status(void) {
    return atomic_load(&w629_origin) | (atomic_load(&m575_lease)?0x100u:0) |
           (atomic_load(&w629_web_ready)?0x200u:0);
}
