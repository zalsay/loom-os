/* Keep the 606 record and its validation completely separate from speech. */
typedef struct {
    m575_profile_t asr;
    char tts[65], voice[33];
} v641_profile;
static bool v641_valid(const v641_profile *p) {
    static const char blank[65]={0};
    return p->asr.provider==M575_COMPATIBLE && m575_profile_valid(&p->asr) &&
        ((!memcmp(p->tts,blank,sizeof p->tts) && !memcmp(p->voice,blank,sizeof p->voice)) ||
         (m575_safe(p->tts,sizeof p->tts,"._-/:") && m575_safe(p->voice,sizeof p->voice,"._-")));
}
/* Generated from the same verified-temp + rename implementation as 606. */
#include "speech_io.inc"

static int v641_submit(v641_profile *p,bool replace) {
    if(!replace) {
        if(*p->asr.key) return L606_INVALID;
        p->asr.key[0]='-';
    }
    if(!v641_valid(p)) return L606_INVALID;
    if(atomic_flag_test_and_set(&m606_busy)) return L606_STORAGE_UNAVAILABLE;
    v641_profile current;
    int load=v641_load(&current);
    int result;
    if(!replace && load==M575_BAD) result=L606_READ_FAILED;
    else if(!replace && (load!=M575_OK || strcmp(p->asr.endpoint,current.asr.endpoint)))
        result=L606_KEY_REQUIRED;
    else {
        if(!replace) memcpy(p->asr.key,current.asr.key,sizeof p->asr.key);
        result=!memcmp(p,&current,sizeof current)?L606_UNCHANGED:
               v641_write(p)?L606_SAVED:L606_WRITE_FAILED;
    }
    m575_wipe(&current,sizeof current);
    atomic_flag_clear(&m606_busy);
    return result;
}

int loom_form_submit(const char *body,size_t bytes) {
    if(!body || !bytes || bytes>LOOM_CONFIG_FORM_MAX) return L606_INVALID;
    if(bytes<4 || memcmp(body,"s=1&",4)) return chat606_submit(body,bytes);
    v641_profile p={.asr.provider=M575_COMPATIBLE};
    char mode[2]={0};
    const char *end=body+bytes;
    unsigned seen=0;
    int result=L606_INVALID;
    body+=4;
    while(body<end) {
        const char *a=memchr(body,'&',(size_t)(end-body));
        if(!a) a=end;
        else if(a+1==end) goto out;
        if(a-body<2 || body[1]!='=') goto out;
        char *dst;
        size_t cap;
        unsigned bit;
#define V641_FIELD(ch,field,n) case ch: dst=field; cap=sizeof(field); bit=1u<<(n); break
        switch(*body) {
            V641_FIELD('u',p.asr.endpoint,0);
            V641_FIELD('m',p.asr.model,1);
            V641_FIELD('k',p.asr.key,2);
            V641_FIELD('r',mode,3);
            V641_FIELD('t',p.tts,4);
            V641_FIELD('v',p.voice,5);
            default: goto out;
        }
#undef V641_FIELD
        if((seen&bit) || !loom_form_text(dst,cap,body+2,a)) goto out;
        seen|=bit;
        body=a==end?end:a+1;
    }
    if(seen==63 && (*mode=='0' || *mode=='1')) result=v641_submit(&p,*mode=='1');
out:
    m575_wipe(&p,sizeof p);
    return result;
}
