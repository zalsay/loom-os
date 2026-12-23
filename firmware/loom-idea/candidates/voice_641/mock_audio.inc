#define V641_HOST
#define heap_caps_malloc(n,flags) malloc(n)
enum { V641_INIT,V641_RECORD,V641_ASR,V641_THINK,V641_TTS,V641_END };
enum { ESP_CODEC_DEV_OK=0,HTTP_EVENT_ON_HEADER=1,HTTP_METHOD_POST=2 };
typedef int esp_codec_dev_handle_t;
typedef struct { int bits_per_sample,channel,channel_mask,sample_rate; } esp_codec_dev_sample_info_t;
typedef struct { int event_id; const char *header_key,*header_value; void *user_data; } esp_http_client_event_t;
typedef struct {
    const char *url;
    int method,timeout_ms,disable_auto_redirect,crt_bundle_attach;
    int (*event_handler)(esp_http_client_event_t *);
    void *user_data;
} esp_http_client_config_t;
#define esp_crt_bundle_attach 1
typedef esp_http_client_config_t *esp_http_client_handle_t;
static esp_http_client_config_t http;
static int codec,opens,recorded,played,requests,status641=200,fail_tts,cut,cancel_at;
static char payload[258000];
static int expected,used,offset;
static bool playback;
static const char *response="{\"text\":\"first question\"}";
static int bsp_audio_codec_microphone_init(void){ return 1; }
static int bsp_audio_codec_speaker_init(void){ return 2; }
static int esp_codec_dev_open(int c,esp_codec_dev_sample_info_t *fmt){
    assert(!codec && fmt->bits_per_sample==16 && fmt->channel==1 && fmt->sample_rate==(c==1?16000:24000));
    opens++; codec=c; recorded=0; return 0;
}
static int esp_codec_dev_set_in_gain(int c,float gain){assert(codec==1 && c==codec);return 0;}
static int esp_codec_dev_set_out_vol(int c,int vol){assert(codec==2 && c==codec);return 0;}
static void capture_step(int);
static int esp_codec_dev_read(int c,void *dst,int n){
    assert(c==1 && c==codec && n==640);
    memset(dst,0x5a,n); recorded+=n;
    capture_step(recorded/640);
    return 0;
}
static int esp_codec_dev_write(int c,void *src,int n){
    assert(c==2 && c==codec && !(n%2));
    assert(played+n<=8 && !memcmp(src,&"abcdefgh"[played],n)); played+=n; return 0;
}
static int esp_codec_dev_close(int c){assert(c==codec);codec=0;return 0;}
esp_http_client_handle_t __real_esp_http_client_init(const esp_http_client_config_t *cfg){
    assert(!codec && cfg->disable_auto_redirect && cfg->crt_bundle_attach && cfg->method==HTTP_METHOD_POST);
    playback=!strcmp(cfg->url,"https://speech.example.org/v1/audio/speech");
    assert(playback || !strcmp(cfg->url,"https://speech.example.org/v1/audio/transcriptions"));
    http=*cfg; requests++; offset=used=0; return &http;
}
int __real_esp_http_client_cleanup(esp_http_client_handle_t h){assert(h==&http);return 0;}
static int esp_http_client_set_header(esp_http_client_handle_t h,const char *key,const char *value){
    if(!strcmp(key,"Authorization")) assert(!strcmp(value,"Bearer mock-speech"));
    else assert(!strcmp(key,"Content-Type") && (playback?!strcmp(value,"application/json"):strstr(value,"multipart/form-data; boundary=")!=NULL));
    return 0;
}
static int esp_http_client_open(esp_http_client_handle_t h,int n){expected=n;return 0;}
static int esp_http_client_write(esp_http_client_handle_t h,const char *s,int n){
    if(n>733)n=733;
    assert(used+n<sizeof payload);memcpy(payload+used,s,n);used+=n;payload[used]=0;return n;
}
static int esp_http_client_fetch_headers(esp_http_client_handle_t h){
    assert(used==expected);
    if(!playback){
        assert(strstr(payload,"name=\"model\"\r\n\r\ntest-asr\r\n") && strstr(payload,"filename=\"speech.wav\""));
        char *wav=strstr(payload,"\r\n\r\nRIFF")+4;
        assert(!memcmp(wav+8,"WAVEfmt ",8) && !memcmp(wav+36,"data",4));
        uint32_t size;memcpy(&size,wav+40,4);assert(size==recorded);
        assert((unsigned char)wav[24]==128 && wav[25]==62 && wav[22]==1 && wav[34]==16);
        assert(wav[44]==0x5a && !strncmp(wav+44+size,"\r\n--",4));
    } else {
        assert(strstr(payload,"\"input\":\"first answer\"") && strstr(payload,"\"response_format\":\"pcm\""));
        esp_http_client_event_t evt={1,"Content-Type",fail_tts?"application/json":"audio/pcm",h->user_data};
        h->event_handler(&evt);
    }
    return 0;
}
static int esp_http_client_get_status_code(esp_http_client_handle_t h){return status641;}
static int esp_http_client_read(esp_http_client_handle_t h,char *dst,int n){
    const char *s=playback?"abcdefgh":response;
    int left=strlen(s)-offset;
    if(n>3)n=3;if(n>left)n=left;
    memcpy(dst,s+offset,n);offset+=n;return n;
}
static bool esp_http_client_is_complete_data_received(esp_http_client_handle_t h){return !cut;}
