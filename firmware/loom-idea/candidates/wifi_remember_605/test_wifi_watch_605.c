/* No network, display or device. Execute the actual Connect/persistence coordinator. */
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdlib.h>
#include <stdatomic.h>
#include <string.h>
#include <stdio.h>

typedef struct {char ssid[33],password[64];} l605_network;
enum { ESP_OK=0, M575_WIFI=0, L605_NO_PROTECTION=-2 };
typedef struct { uint8_t ssid[33]; } wifi_ap_record_t;
typedef struct {
    int page,edit,loaded;
    void *wifi_note;
    bool wifi_new;
    char ssid[33],pass[64];
} m575_ui_t;
static m575_ui_t *m575_ui;
typedef struct lv_timer { void (*fn)(struct lv_timer *); bool active; } lv_timer_t;
static lv_timer_t timer;
static atomic_bool m575_lease;
static atomic_uint l605_associations;
static unsigned connections,saves,frees,notes;
static void *m584_job;
static bool sent=true,allow_job=true;
static char radio_ssid[33];
static uint32_t now;
static l605_network saved;
static void *last_allocation;

static void *m575_private(size_t n) { assert(!last_allocation); return last_allocation=calloc(1,n); }
static void m575_wipe(void *p,size_t n) { memset(p,0,n); }
static void fake_free(void *p) {
    assert(p==last_allocation);
    /* Caller clears the password before free. All other fields also zeroed. */
    for(size_t i=0;i<sizeof(l605_network);++i) assert(!((unsigned char *)p)[i]);
    last_allocation=NULL;
    ++frees;
    free(p);
}
static bool m575_connect(const char *ssid,const char *pass) {
    assert(ssid[0] && pass[0]); ++connections;
    atomic_store(&m575_lease,false);
    return sent;
}
static int esp_wifi_sta_get_ap_info(wifi_ap_record_t *out) {
    memcpy(out->ssid,radio_ssid,sizeof out->ssid);
    return ESP_OK;
}
static uint32_t lv_tick_get(void) { return now; }
static uint32_t lv_tick_elaps(uint32_t start) { return now-start; }
static void lv_label_set_text(void *label,const char *note) {
    assert(label && note[0]); ++notes;
}
static void lv_timer_delete(lv_timer_t *t) { assert(t==&timer && t->active); t->active=false; }
static lv_timer_t *lv_timer_create(void (*fn)(lv_timer_t *),unsigned ms,void *p) {
    assert(!timer.active && ms==500 && !p);
    timer.fn=fn; timer.active=true; return &timer;
}
static bool m584_queue(m575_ui_t *u,unsigned kind,const l605_network *n) {
    assert(!u && kind==3 && n && n->ssid[0] && n->password[0]);
    if(!allow_job) return false;
    saved=*n;
    ++saves;
    return true;
}
#define free fake_free
#include "wifi_watch_605.inc"
#undef free

int main(void) {
    m575_ui_t u={.page=M575_WIFI,.wifi_new=true,.loaded=0,.wifi_note=&u,
                .ssid="mock-wifi",.pass="mock-password-never-real"};
    m575_ui=&u;
    strcpy(radio_ssid,u.ssid);
    assert(!connections && !saves && !timer.active); /* passive open/boot */
    assert(l605_connect_page(&u) && connections==1 && !saves);
    assert(timer.active && l605_pending && l605_pending->generation==0);
    assert(!l605_connect_page(&u) && connections==1); /* duplicate while awaiting association */
    atomic_store(&m575_lease,true);
    timer.fn(&timer);
    assert(!saves && timer.active); /* preexisting readiness, no new association */
    atomic_fetch_add(&l605_associations,1);
    strcpy(radio_ssid,"different-fixture");
    timer.fn(&timer);
    assert(!saves && timer.active); /* matching attempt required */
    strcpy(radio_ssid,u.ssid);
    atomic_store(&m575_lease,false);
    timer.fn(&timer);
    assert(!saves && timer.active); /* still no valid address/route */
    atomic_store(&m575_lease,true);
    m575_ui=NULL; /* closing the page does not cancel the explicit attempt */
    timer.fn(&timer);
    assert(saves==1 && frees==1 && !timer.active && !l605_pending &&
           !strcmp(saved.ssid,u.ssid) && !strcmp(saved.password,u.pass));
    m575_ui=&u;
    u.wifi_new=false;
    assert(l605_connect_page(&u) && !timer.active && saves==1); /* unchanged saved net: no write */
    u.wifi_new=true;
    u.loaded=L605_NO_PROTECTION;
    assert(l605_connect_page(&u) && !timer.active && saves==1); /* connection works without storage */
    u.loaded=0;
    assert(l605_connect_page(&u) && timer.active);
    now+=26000;
    timer.fn(&timer);
    assert(!timer.active && frees==2 && !l605_pending && saves==1); /* not connected: never replace */
    sent=false;
    assert(!l605_connect_page(&u) && frees==3 && saves==1 && !timer.active);
    sent=true;
    assert(l605_connect_page(&u) && timer.active);
    atomic_fetch_add(&l605_associations,1); atomic_store(&m575_lease,true);
    allow_job=false;
    m584_job=&timer;
    timer.fn(&timer);
    assert(l605_pending && timer.active && saves==1);
    m584_job=NULL;
    timer.fn(&timer);
    assert(saves==1 && frees==4 && !last_allocation && !timer.active && notes==3);
    puts("PASS manual only, newer matching association and address, no save on fail/timeout, temporary wipe, no unchanged rewrite");
}
