#ifndef V641_HOST
#include "bsp/esp_mosaico.h"
#include "esp_codec_dev.h"
#include "esp_crt_bundle.h"
#include "esp_http_client.h"
#include "esp_heap_caps.h"
#endif
#include <strings.h>
#include "wire.inc"

/* Manual, single-use requests. Do not put speech keys in Claw's HTTP reuse pool. */
extern esp_http_client_handle_t __real_esp_http_client_init(const esp_http_client_config_t *);
extern esp_err_t __real_esp_http_client_cleanup(esp_http_client_handle_t);
typedef struct {
    a627_job *job;
    esp_http_client_handle_t client;
    int64_t deadline;
    bool audio;
} v641_request;

static esp_err_t v641_header(esp_http_client_event_t *e) {
    if(e->event_id==HTTP_EVENT_ON_HEADER && !strcasecmp(e->header_key,"Content-Type")) {
        const char *v=e->header_value;
        size_t n=strcspn(v,"; ");
        ((v641_request *)e->user_data)->audio=
            (n==9 && !strncasecmp(v,"audio/pcm",n)) ||
            (n==24 && !strncasecmp(v,"application/octet-stream",n));
    }
    return ESP_OK;
}
static bool v641_live(v641_request *r) {
    return !atomic_load(&r->job->cancel) && atomic_load(&m575_lease) && esp_timer_get_time()<r->deadline;
}
static bool v641_open(v641_request *r,const m575_profile_t *p,bool tts,int bytes) {
    char url[164],auth[208];
    snprintf(url,sizeof url,"%s%saudio/%s",p->endpoint,p->endpoint[strlen(p->endpoint)-1]=='/'?"":"/",
             tts?"speech":"transcriptions");
    esp_http_client_config_t cfg={
        .url=url,.method=HTTP_METHOD_POST,.timeout_ms=15000,.disable_auto_redirect=true,
        .crt_bundle_attach=esp_crt_bundle_attach,.event_handler=v641_header,.user_data=r
    };
    r->deadline=esp_timer_get_time()+(tts?65000000:35000000);
    if(!v641_live(r) || !(r->client=__real_esp_http_client_init(&cfg))) return false;
    snprintf(auth,sizeof auth,"Bearer %s",p->key);
    bool ok=esp_http_client_set_header(r->client,"Authorization",auth)==ESP_OK;
    m575_wipe(auth,sizeof auth);
    return ok && esp_http_client_set_header(r->client,"Content-Type",tts?"application/json":
        "multipart/form-data; boundary=" V641_BOUNDARY)==ESP_OK &&
        v641_live(r) && esp_http_client_open(r->client,bytes)==ESP_OK;
}
static bool v641_send(v641_request *r,const void *buf,size_t n) {
    const char *p=buf;
    while(n && v641_live(r)) {
        int k=esp_http_client_write(r->client,p,n>4096?4096:(int)n);
        if(k<=0 || (size_t)k>n) return false;
        p+=k;
        n-=k;
    }
    return !n;
}
static const char *v641_transcribe(a627_job *j,const m575_profile_t *p,uint8_t *wav,size_t pcm) {
    char head[448];
    int n=v641_form(head,sizeof head,p->model,wav,pcm);
    v641_request r={.job=j};
    const char *err="ASR request failed. Check network and address.";
    char *body=m575_private(8193);
    if(!body) return "Not enough memory for ASR.";
    if(!n || !v641_open(&r,p,false,n+V641_WAV+pcm+sizeof v641_end-1) ||
       !v641_send(&r,head,n) || !v641_send(&r,wav,V641_WAV+pcm) ||
       !v641_send(&r,v641_end,sizeof v641_end-1) || !v641_live(&r) ||
       esp_http_client_fetch_headers(r.client)<0) goto end;
    int status=esp_http_client_get_status_code(r.client);
    if(status!=200) {
        err=status==401 || status==403?"Check the ASR API key.":
            status==429?"ASR rate limit. Try later.":"ASR rejected the request. Check address and model.";
        goto end;
    }
    size_t used=0;
    err="Incomplete or oversized ASR response.";
    while(v641_live(&r)) {
        int k=esp_http_client_read(r.client,body+used,8193-used);
        if(k<0) goto end;
        if(!k) break;
        used+=k;
        if(used>8192) goto end;
    }
    if(v641_live(&r) && esp_http_client_is_complete_data_received(r.client))
        err=v641_parse(body,used,j->prompt,sizeof j->prompt);
end:
    if(r.client) __real_esp_http_client_cleanup(r.client);
    m575_wipe(body,8193);
    free(body);
    return err;
}

static const char *v641_listen(a627_job *j,v641_profile *p) {
    int loaded=v641_load(p);
    if(loaded!=M575_OK) return loaded==M575_EMPTY?
        "Open Tools > AI Model > ASR to set up speech recognition.":"Cannot read ASR settings.";
    if(atomic_load(&j->cancel)) return "Cancelled.";
    const char *err="Microphone unavailable.";
    uint8_t *wav=m575_private(V641_MAX+V641_WAV);
    int16_t *block=heap_caps_malloc(640,MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT);
    if(!wav || !block) { err="Not enough memory to record."; goto out; }
    esp_codec_dev_handle_t mic=bsp_audio_codec_microphone_init();
    esp_codec_dev_sample_info_t fmt={.bits_per_sample=16,.channel=1,.channel_mask=1,.sample_rate=V641_RATE};
    if(!mic || atomic_load(&j->cancel) || esp_codec_dev_open(mic,&fmt)!=ESP_CODEC_DEV_OK) goto out;
    bool ok=esp_codec_dev_set_in_gain(mic,24.0f)==ESP_CODEC_DEV_OK;
    size_t pcm=0;
    int64_t until=esp_timer_get_time()+8000000;
    if(ok) atomic_store(&j->phase,V641_RECORD);
    while(ok && pcm<V641_MAX && esp_timer_get_time()<until &&
          !atomic_load(&j->stop) && !atomic_load(&j->cancel)) {
        ok=esp_codec_dev_read(mic,block,640)==ESP_CODEC_DEV_OK;
        if(ok) { memcpy(wav+V641_WAV+pcm,block,640); pcm+=640; }
    }
    ok=esp_codec_dev_close(mic)==ESP_CODEC_DEV_OK && ok;
    if(!ok || atomic_load(&j->cancel)) goto out;
    if(pcm<6400) { err="Recording too short. Try again."; goto out; }
    atomic_store(&j->phase,V641_ASR);
    err=v641_transcribe(j,&p->asr,wav,pcm);
out:
    if(block) { m575_wipe(block,640); free(block); }
    if(wav) { m575_wipe(wav,V641_MAX+V641_WAV); free(wav); }
    return err;
}
