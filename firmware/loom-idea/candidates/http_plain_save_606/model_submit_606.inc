#include "model_profile_606.h"
/* Same profile validation as the board; do not reuse keys across providers. */
static int l606_model_submit(m575_profile_t *p, bool replace_key) {
    if(replace_key) {
        if(!m575_profile_valid(p)) return L606_INVALID;
        return m575_save(p) ? L606_SAVED : L606_WRITE_FAILED;
    }
    if(p->key[0]) return L606_INVALID;
    p->key[0]='-';
    if(!m575_profile_valid(p)) return L606_INVALID;
    if(atomic_flag_test_and_set(&m606_busy)) return L606_STORAGE_UNAVAILABLE;
    m575_profile_t current;
    int load=m575_load(&current);
    int result=L606_KEY_REQUIRED;
    if(load==M575_BAD) result=L606_READ_FAILED;
    else if(load==M575_OK && p->provider==current.provider &&
            !strcmp(p->endpoint,current.endpoint)) {
        memcpy(p->key,current.key,sizeof p->key);
        result=!memcmp(p,&current,sizeof current) ? L606_UNCHANGED :
            m606_write(p) ? L606_SAVED : L606_WRITE_FAILED;
    }
    m575_wipe(&current,sizeof current);
    atomic_flag_clear(&m606_busy);
    return result;
}

static int loom_form_hex(unsigned v) {
    if(v>='0' && v<='9') return (int)(v-'0');
    v|=32;
    return v>='a' && v<='f' ? (int)(v-'a'+10) : -1;
}

static bool loom_form_text(char *out,size_t cap,const char *from,const char *end) {
    size_t i=0;
    for(; from<end; ++from) {
        unsigned ch=(unsigned char)*from;
        if(ch=='%') {
            if(end-from<3) return false;
            const int a=loom_form_hex((unsigned char)from[1]);
            const int b=loom_form_hex((unsigned char)from[2]);
            if(a<0 || b<0) return false;
            ch=(unsigned)(a*16+b);
            from+=2;
        } else if(ch=='+') ch=' ';
        if(!ch || ch<0x20 || ch>=0x7f || i==cap-1) return false;
        out[i++]=(char)ch;
    }
    out[i]=0;
    return true;
}

/* Parse urlencoded body and commit. Returns int. */
int loom_form_submit(const char *body,size_t bytes) {
    if(!body || !bytes || bytes>LOOM_CONFIG_FORM_MAX) return L606_INVALID;
    m575_profile_t p={0};
    const char *end=body+bytes;
    unsigned fields=0;
    char provider[2]={0},effort[2]={0},mode[2]={0};
    int result=L606_INVALID;
    while(body<end) {
        const char *a=memchr(body,'&',(size_t)(end-body));
        if(!a) a=end;
        else if(a+1==end) goto done;
        const char *v=memchr(body,'=',(size_t)(a-body));
        if(!v || v!=body+1) goto done;
        char *dest;
        size_t cap;
        unsigned bit;
        switch(*body) {
        case 'p': dest=provider; cap=sizeof provider; bit=1; break;
        case 'e': dest=effort; cap=sizeof effort; bit=2; break;
        case 'u': dest=p.endpoint; cap=sizeof p.endpoint; bit=4; break;
        case 'm': dest=p.model; cap=sizeof p.model; bit=8; break;
        case 'k': dest=p.key; cap=sizeof p.key; bit=16; break;
        case 'r': dest=mode; cap=sizeof mode; bit=32; break;
        default: goto done;
        }
        if((fields&bit) || !loom_form_text(dest,cap,v+1,a)) goto done;
        fields|=bit;
        body=a==end?end:a+1;
    }
    if(fields!=63 || provider[0]<'0' || provider[0]>='0'+M575_PROVIDER_COUNT ||
       effort[0]<'0' || effort[0]>='0'+M575_EFFORT_COUNT ||
       (mode[0]!='0' && mode[0]!='1')) goto done;
    p.provider=(uint8_t)(provider[0]-'0');
    p.effort=(uint8_t)(effort[0]-'0');
    result=l606_model_submit(&p,mode[0]=='1');
done:
    m575_wipe(&p,sizeof p);
    return result;
}
