#include "model_profile_575.h"
#include <string.h>
const char *const m575_providers[M575_PROVIDER_COUNT]={"OpenAI","Anthropic","Gemini","Compatible"};
const char *const m575_depths[M575_EFFORT_COUNT]={"Default","Low","Medium","High"};
const char *const m575_endpoints[M575_PROVIDER_COUNT]={
    "https://api.openai.com/v1","https://api.anthropic.com/v1",
    "https://generativelanguage.googleapis.com/v1beta",""
};

void m575_wipe(void *s,size_t n) {
    volatile unsigned char *p=s;
    while(n--) *p++=0;
}
static bool m575_letters(int x) {
    return ('a'<=x && x<='z') || ('A'<=x && x<='Z') || ('0'<=x && x<='9');
}
static bool m575_safe(const char *s,size_t cap,const char *extra) {
    const char *const end=memchr(s,0,cap);
    if(!end || end==s) return false;
    for(const char *p=s;p<end;p++)
        if(!m575_letters((unsigned char)*p) && !strchr(extra,(unsigned char)*p)) return false;
    for(const char *p=end+1;p<s+cap;p++) if(*p) return false;
    return true;
}
static bool m575_endpoint(const char *s,size_t cap) {
    if(!m575_safe(s,cap,"./-_:~") || strncmp(s,"https://",8)) return false;
    const char *host=s+8,*p=host;
    while(m575_letters((unsigned char)*p)||*p=='-'||*p=='.') p++;
    if(p==host || *host=='.' || p[-1]=='.' || p[-1]=='-' || strstr(host,"..") || !memchr(host,'.',(size_t)(p-host))) return false;
    /* No credentials, query, fragments, escaped separators, alternate protocol,
       or arbitrary ports. The address is only stored; no network job goes out. */
    return (p==host+strlen(host)||*p=='/') && !strchr(p,':') && !strstr(p,"//");
}
bool m575_reasoning(unsigned provider,const char *model) {
    return provider==M575_OPENAI && (!strcmp(model,"o3") || !strcmp(model,"o3-mini") || !strcmp(model,"o4-mini"));
}
bool m575_profile_valid(const m575_profile_t *p) {
    return p && p->provider<M575_PROVIDER_COUNT && p->effort<M575_EFFORT_COUNT &&
           m575_endpoint(p->endpoint,sizeof p->endpoint) &&
           m575_safe(p->model,sizeof p->model,"._-/:" ) &&
           m575_safe(p->key,sizeof p->key,"._-+/=:%") &&
           (!p->effort || m575_reasoning(p->provider,p->model));
}
void m575_key_mask(const char *key,char out[13]) {
    memset(out,0,13);
    if(!key || !*key) return;
    size_t n=strnlen(key,193);
    if(n<10 || n==193) { memcpy(out,"********",8); return; }
    out[0]=key[0]; out[1]=key[1];
    memcpy(out+2,"********",8);
    out[10]=key[n-2]; out[11]=key[n-1];
}
