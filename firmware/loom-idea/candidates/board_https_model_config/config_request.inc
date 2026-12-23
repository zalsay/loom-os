/* Pure dedicated route contract: no socket, trust enrollment, secrets returned,
 * or generic command handler. Include after model_submit.inc. Authorization is
 * supplied only from the authenticated TLS session, never from HTTP fields. */
#define LOOM_CONFIG_PATH "/loom/config"
#define LOOM_CONFIG_FORM_MAX 1280u
#define LOOM_CONFIG_FORM_TYPE "application/x-www-form-urlencoded"
#include <string.h>

static bool loom_form_write_allowed(bool authenticated, const char *path,
        const char *identity, const char *host, const char *origin, const char *type) {
    if(!authenticated || !path || !identity || !host || !origin || !type ||
            strcmp(path,LOOM_CONFIG_PATH) || strcmp(host,identity) ||
            strcmp(type,LOOM_CONFIG_FORM_TYPE)) return false;
    return !strncmp(origin,"https://",8) && origin[8] && !strcmp(origin+8,identity);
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

/* Caller must wipe the receive buffer. No storage call unless all fields decode
 * and validated input reaches the existing native commit operation. */
static l616_commit_result loom_form_submit(const char *body,size_t bytes) {
    if(!body || !bytes || bytes>LOOM_CONFIG_FORM_MAX) return L616_INVALID;
    m575_profile_t p={0};
    const char *end=body+bytes;
    unsigned fields=0;
    char provider[2]={0},effort[2]={0},mode[2]={0};
    l616_commit_result result=L616_INVALID;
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
    result=l616_model_submit(&p,mode[0]=='1');
done:
    m575_wipe(&p,sizeof p);
    return result;
}
