/* Device-side verifier for a SINGLE revocable model-config browser authority.
 * This module never issues credentials or accepts records from HTTP. Include
 * after the existing model profile primitives for m575_wipe. */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#define L618_COOKIE "__Host-LoomModelConfig"
#define L618_TOKEN_HEX_BYTES 64u
#define L618_COOKIE_HEADER_MAX 512u
#define L618_GRANT_LEN 68u
#define L618_TAG_LEN 32u

typedef bool (*l618_mac_fn)(const uint8_t *,size_t,uint8_t [L618_TAG_LEN]);
typedef struct {
    l618_mac_fn mac;
    bool has_account;
    uint8_t digest[L618_TAG_LEN];
} l618_grant;

static bool l618_equal(const uint8_t *a,const uint8_t *b) {
    unsigned diff=0;
    for(size_t i=0;i<L618_TAG_LEN;i++) diff|=(unsigned)(a[i]^b[i]);
    return diff==0;
}
static bool l618_mac_domain(l618_mac_fn mac,const char *domain,size_t len,const uint8_t *body,size_t n,uint8_t tag[L618_TAG_LEN]) {
    uint8_t msg[80]={0};
    if(!mac || !domain || !len || !body || !n || len>sizeof msg || n>sizeof msg-len) return false;
    memcpy(msg,domain,len);
    memcpy(msg+len,body,n);
    const bool ok=mac(msg,len+n,tag);
    m575_wipe(msg,sizeof msg);
    return ok;
}
static bool l618_proof(l618_mac_fn mac,const uint8_t token[L618_TAG_LEN],uint8_t digest[L618_TAG_LEN]) {
    static const char scope[]="loom/model/config/cookie/v1";
    return l618_mac_domain(mac,scope,sizeof scope,token,L618_TAG_LEN,digest);
}
static bool l618_record_seal(l618_mac_fn mac,const uint8_t payload[36],uint8_t tag[L618_TAG_LEN]) {
    static const char scope[]="loom/model/config/record/v1";
    return l618_mac_domain(mac,scope,sizeof scope,payload,36,tag);
}

/* Valid revoked record has its own marker and never authorizes. Old profile,
 * network settings, pairing records and unsealed bytes cannot be interpreted
 * as grants. The immutable RAM view is cleared on failed loads. */
static bool l618_load_authenticated(l618_grant *g,l618_mac_fn mac,const uint8_t *bytes,size_t n) {
    if(!g) return false;
    m575_wipe(g,sizeof *g);
    if(!mac || !bytes || n!=L618_GRANT_LEN || bytes[0]!='L' || bytes[1]!='M' ||
       bytes[2]!=1 || bytes[3]>1) return false;
    uint8_t tag[L618_TAG_LEN]={0};
    bool matched=l618_record_seal(mac,bytes,tag) && l618_equal(tag,bytes+36);
    m575_wipe(tag,sizeof tag);
    if(!matched) return false;
    if(!bytes[3]) return true;
    unsigned nonzero=0;
    for(size_t i=0;i<L618_TAG_LEN;i++) nonzero|=bytes[4+i];
    if(!nonzero) return false;
    g->mac=mac;
    g->has_account=true;
    memcpy(g->digest,bytes+4,sizeof g->digest);
    return true;
}

static int l618_lower_hex(unsigned c) {
    if(c>='0' && c<='9') return (int)(c-'0');
    return c>='a' && c<='f' ? (int)(c-'a'+10) : -1;
}
static bool l618_extract(const char *field,size_t len,uint8_t out[L618_TAG_LEN]) {
    const size_t keylen=sizeof L618_COOKIE-1;
    if(!field || !len || len>L618_COOKIE_HEADER_MAX) return false;
    for(size_t i=0;i<len;i++) {
        if((uint8_t)field[i]<0x20u || (uint8_t)field[i]>=0x7fu) return false;
    }
    bool found=false;
    for(size_t i=0;i<len;) {
        while(i<len && field[i]==' ') i++;
        size_t end=i;
        while(end<len && field[end]!=';') end++;
        if(end-i>=keylen+1 && field[i+keylen]=='=' && !memcmp(field+i,L618_COOKIE,keylen)) {
            const char *p=field+i+keylen+1;
            if(found || (size_t)(field+end-p)!=L618_TOKEN_HEX_BYTES) return false;
            for(size_t j=0;j<L618_TAG_LEN;j++) {
                const int a=l618_lower_hex((uint8_t)p[2*j]);
                const int b=l618_lower_hex((uint8_t)p[2*j+1]);
                if(a<0 || b<0) return false;
                out[j]=(uint8_t)(16*a+b);
            }
            found=true;
        }
        i=end<len?end+1:end;
    }
    return found;
}
static bool l618_check_cookie(const l618_grant *g,const char *field,size_t len) {
    if(!g || !g->has_account || !g->mac) return false;
    uint8_t token[L618_TAG_LEN]={0}, proof[L618_TAG_LEN]={0};
    const bool ok=l618_extract(field,len,token) && l618_proof(g->mac,token,proof) &&
                  l618_equal(g->digest,proof);
    m575_wipe(token,sizeof token);
    m575_wipe(proof,sizeof proof);
    return ok;
}
