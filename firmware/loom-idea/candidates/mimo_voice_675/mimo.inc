/* MiMo v2.5 ASR and TTS share the saved speech endpoint, not the Agent key. */
#ifndef V641_HOST
#include "mbedtls/base64.h"
#endif
static bool mimo_asr(const m575_profile_t *p) { return !strcmp(p->model,"mimo-v2.5-asr"); }
static bool mimo_tts(const char *model) { return !strcmp(model,"mimo-v2.5-tts"); }

/* Send a single JSON document in blocks; no second recording-sized buffer. */
static bool mimo_recording(v641_request *r,const m575_profile_t *p,const uint8_t *wav,size_t n) {
    static const char head[]="{\"model\":\"mimo-v2.5-asr\",\"messages\":[{\"role\":\"user\",\"content\":["
        "{\"type\":\"input_audio\",\"input_audio\":{\"data\":\"data:audio/wav;base64,";
    static const char tail[]="\"}}]}],\"stream\":false}";
    unsigned char *buf=m575_private(4097);
    if(!buf) return false;
    size_t bytes=sizeof head-1+4*((n+2)/3)+sizeof tail-1;
    bool ok=v641_open(r,p,false,true,bytes) && v641_send(r,head,sizeof head-1);
    while(ok && n) {
        size_t block=n>3072?3072:n, used=0;
        ok=mbedtls_base64_encode(buf,4097,&used,wav,block)==0 && v641_send(r,buf,used);
        n-=block;
        wav+=block;
    }
    m575_wipe(buf,4097);
    free(buf);
    return ok && v641_send(r,tail,sizeof tail-1);
}

static char *mimo_synthesis(const v641_profile *p,const char *reply) {
    cJSON *obj=cJSON_CreateObject(), *messages, *audio, *turn;
    char *json=NULL;
    if(obj && cJSON_AddStringToObject(obj,"model",p->tts) && cJSON_AddBoolToObject(obj,"stream",true) &&
       (audio=cJSON_AddObjectToObject(obj,"audio")) && cJSON_AddStringToObject(audio,"format","pcm16") &&
       cJSON_AddStringToObject(audio,"voice",p->voice) && (messages=cJSON_AddArrayToObject(obj,"messages"))) {
        turn=cJSON_CreateObject();
        if(!cJSON_AddItemToArray(messages,turn)) cJSON_Delete(turn);
        else if(cJSON_AddStringToObject(turn,"role","assistant") && cJSON_AddStringToObject(turn,"content",reply))
            json=cJSON_PrintUnformatted(obj);
    }
    cJSON_Delete(obj);
    return json;
}

/* Bound a single SSE event, not the whole response. Retain a split 16-bit
 * sample between events. Only pass complete PCM samples to the audio driver. */
typedef struct {
    v641_request *request;
    esp_codec_dev_handle_t speaker;
    unsigned char *block;
    size_t total, carry;
    bool done;
} mimo_player;
static bool mimo_pcm(mimo_player *s,const char *b64) {
    size_t n=strlen(b64);
    if(n%4) return false;
    while(n) {
        size_t k=n>2560?2560:n, used=0;
        if(!v641_live(s->request) || (k<n && memchr(b64,'=',k)) ||
           mbedtls_base64_decode(s->block+s->carry,1920,&used,(const unsigned char *)b64,k)!=0 || !used)
            return false;
        used+=s->carry;
        s->carry=used%2;
        used-=s->carry;
        s->total+=used;
        if(s->total>48000*45 || (used && esp_codec_dev_write(s->speaker,s->block,used)!=ESP_CODEC_DEV_OK)) return false;
        if(s->carry) s->block[0]=s->block[used];
        b64+=k; n-=k;
    }
    return true;
}
static bool mimo_event(mimo_player *s,char *line) {
    if(strncmp(line,"data:",5)) return true;
    line+=5;
    while(*line==' ') line++;
    if(!strcmp(line,"[DONE]")) { s->done=true; return true; }
    if(!*line) return true;
    if(!v675_json_ok(line,strlen(line))) return false;
    cJSON *root=cJSON_ParseWithOpts(line,NULL,true);
    cJSON *choices=cJSON_GetObjectItemCaseSensitive(root,"choices");
    cJSON *delta=cJSON_GetObjectItemCaseSensitive(cJSON_GetArrayItem(choices,0),"delta");
    cJSON *audio=cJSON_GetObjectItemCaseSensitive(delta,"audio");
    cJSON *data=cJSON_GetObjectItemCaseSensitive(audio,"data");
    bool ok=cJSON_IsArray(choices) && !cJSON_GetObjectItemCaseSensitive(root,"error") &&
        (!data || (cJSON_IsString(data) && mimo_pcm(s,data->valuestring)));
    cJSON_Delete(root);
    return ok;
}
static bool mimo_stream(v641_request *r,esp_codec_dev_handle_t speaker,void *buf) {
    enum { LIMIT=131072, CHUNK=2048 };
    char *line=m575_private(LIMIT+1+CHUNK);
    if(!line) return false;
    char *input=line+LIMIT+1;
    size_t used=0;
    mimo_player s={.request=r,.speaker=speaker,.block=buf};
    while(!s.done && v641_live(r)) {
        int n=esp_http_client_read(r->client,input,CHUNK);
        if(n<0) break;
        if(!n) {
            if(used && esp_http_client_is_complete_data_received(r->client)) {
                line[used]=0;
                if(!mimo_event(&s,line)) goto end;
            }
            break;
        }
        for(int i=0;i<n && !s.done;i++) {
            if(input[i]=='\n') {
                if(used && line[used-1]=='\r') used--;
                line[used]=0;
                if(!mimo_event(&s,line)) goto end;
                used=0;
            } else {
                if(!input[i] || used==LIMIT) goto end;
                line[used++]=input[i];
            }
        }
    }
end:
    m575_wipe(line,LIMIT+1+CHUNK);
    free(line);
    return s.done && s.total && !s.carry && v641_live(r);
}
