/* UI thread owns the pending secrets and timer. The Wi-Fi SDK event task
 * publishes only association generation and the existing ready bit. */
typedef struct {
    l605_network profile;
    unsigned generation;
    uint32_t started;
} l605_attempt;
static l605_attempt *l605_pending;

static void l605_note(const char *note) {
    m575_ui_t *u=m575_ui;
    if(u && u->page==M575_WIFI && !u->edit && u->wifi_note)
        lv_label_set_text(u->wifi_note,note);
}

static void l605_observe_connect(lv_timer_t *t) {
    l605_attempt *a=l605_pending;
    wifi_ap_record_t station={0};
    if(!a) { lv_timer_delete(t); return; }
    const bool done=atomic_load(&m575_lease) &&
        atomic_load(&l605_associations)!=a->generation &&
        esp_wifi_sta_get_ap_info(&station)==ESP_OK &&
        !memcmp(station.ssid,a->profile.ssid,strlen(a->profile.ssid)) &&
        (strlen(a->profile.ssid)==sizeof(station.ssid) || !station.ssid[strlen(a->profile.ssid)]);
    const bool expired=lv_tick_elaps(a->started)>=25000;
    if((!done || m584_job) && !expired) return;
    l605_pending=NULL;
    lv_timer_delete(t);
    if(!done || !m584_queue(NULL,3,&a->profile))
        l605_note("Network was not saved.");
    m575_wipe(a,sizeof *a);
    free(a);
}

static bool l605_connect_page(m575_ui_t *u) {
    if(l605_pending) {
        l605_note("Wait for the current connection.");
        return false;
    }
    if(!u->wifi_new || u->loaded==L605_NO_PROTECTION)
        return m575_connect(u->ssid,u->pass);
    l605_attempt *a=m575_private(sizeof *a);
    if(a) {
        memcpy(a->profile.ssid,u->ssid,sizeof a->profile.ssid);
        memcpy(a->profile.password,u->pass,sizeof a->profile.password);
        a->started=lv_tick_get();
        a->generation=atomic_load(&l605_associations);
    }
    if(!m575_connect(u->ssid,u->pass)) {
        if(a) { m575_wipe(a,sizeof *a); free(a); }
        return false;
    }
    if(a) {
        if(lv_timer_create(l605_observe_connect,500,NULL)) l605_pending=a;
        else { m575_wipe(a,sizeof *a); free(a); }
    }
    return true;
}
