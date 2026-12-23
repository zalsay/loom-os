/* Only the local conversation is retained. Bind it to the exact saved profile.
 * No tool transcript, reasoning text, profile or API key is written to this file. */
#ifndef A627_FILE
#define A627_FILE "/nand/loom-os/agent-history-v1"
#endif
#define A627_TEMP A627_FILE ".new"
enum { A627_TURNS=4 };
typedef struct { char user[193], answer[769]; } a627_turn;
typedef struct {
    uint8_t profile[32];
    unsigned count;
    a627_turn turns[A627_TURNS];
} a627_history;
static a627_history *a627_cache;
extern bool loom_system_sha256(const unsigned char *,size_t,unsigned char [32]);

static void a627_copy(char *dst,size_t cap,const char *src) {
    size_t n=strnlen(src,cap);
    if(n==cap) {
        n=cap-1;
        while(n && ((unsigned char)src[n]&0xc0)==0x80) --n;
    }
    memcpy(dst,src,n);
    dst[n]=0;
}

static char *a627_messages(const a627_history *h) {
    cJSON *a=cJSON_CreateArray();
    if(!a) return NULL;
    char *text=NULL;
    for(unsigned i=0;i<h->count;i++) {
        for(unsigned role=0;role<2;role++) {
            cJSON *m=cJSON_CreateObject();
            if(!m || !cJSON_AddItemToArray(a,m)) { cJSON_Delete(m); goto end; }
            if(!cJSON_AddStringToObject(m,"role",role?"assistant":"user") ||
               !cJSON_AddStringToObject(m,"content",role?h->turns[i].answer:h->turns[i].user)) goto end;
        }
    }
    text=cJSON_PrintUnformatted(a);
end:
    cJSON_Delete(a);
    return text;
}

typedef struct { uint8_t nonce[12], data[sizeof(a627_history)], tag[16]; } a627_record;
#ifndef AGENT_HOST
static bool a627_crypt(bool seal,a627_history *h,a627_record *b) {
    static const uint8_t domain[]="loom/agent/history/v1/key";
    static const uint8_t aad[]="loom/agent/history/v1/record";
    int slot=m575_key_id();
    if(slot<0) return false;
    esp_gcm_context g;
    uint8_t key[32];
    esp_aes_gcm_init(&g);
    bool ok=esp_hmac_calculate((hmac_key_id_t)slot,domain,sizeof domain,key)==ESP_OK &&
        esp_aes_gcm_setkey(&g,MBEDTLS_CIPHER_ID_AES,key,256)==0;
    if(ok && seal) {
        esp_fill_random(b->nonce,sizeof b->nonce);
        ok=esp_aes_gcm_crypt_and_tag(&g,ESP_AES_ENCRYPT,sizeof *h,b->nonce,sizeof b->nonce,
             aad,sizeof aad,(const uint8_t *)h,b->data,sizeof b->tag,b->tag)==0;
    } else if(ok) {
        ok=esp_aes_gcm_auth_decrypt(&g,sizeof *h,b->nonce,sizeof b->nonce,aad,sizeof aad,
             b->tag,sizeof b->tag,b->data,(uint8_t *)h)==0;
    }
    esp_aes_gcm_free(&g);
    m575_wipe(key,sizeof key);
    return ok;
}
#else
static bool a627_crypt(bool,a627_history *,a627_record *);
#endif

static bool a627_read(a627_history *h) {
    int f=open(A627_FILE,O_RDONLY|O_NOFOLLOW|O_NONBLOCK);
    if(f<0) return false;
    struct stat st;
    a627_record *b=m575_private(sizeof *b);
    bool ok=b && !fstat(f,&st) && S_ISREG(st.st_mode) && st.st_size==sizeof *b &&
            read(f,b,sizeof *b)==sizeof *b;
    if(close(f)) ok=false;
    if(ok) ok=a627_crypt(false,h,b) && h->count<=A627_TURNS;
    free(b);
    for(unsigned i=0;ok && i<h->count;i++)
        ok=!h->turns[i].user[sizeof h->turns[i].user-1] &&
           !h->turns[i].answer[sizeof h->turns[i].answer-1];
    return ok;
}

static a627_history *a627_load(const m575_profile_t *p) {
    uint8_t profile[32];
    if(!loom_system_sha256((const unsigned char *)p,sizeof *p,profile)) return NULL;
    if(!a627_cache) {
        a627_cache=m575_private(sizeof *a627_cache);
        if(!a627_cache) return NULL;
        if(!a627_read(a627_cache)) m575_wipe(a627_cache,sizeof *a627_cache);
    }
    if(memcmp(profile,a627_cache->profile,sizeof profile)) {
        m575_wipe(a627_cache,sizeof *a627_cache);
        memcpy(a627_cache->profile,profile,sizeof profile);
    }
    return a627_cache;
}
static bool a627_remember(a627_history *h,const char *prompt,const char *reply) {
    if(h->count==A627_TURNS) {
        --h->count;
        memmove(h->turns,h->turns+1,h->count*sizeof(a627_turn));
    }
    a627_turn *t=&h->turns[h->count++];
    m575_wipe(t,sizeof *t);
    a627_copy(t->user,sizeof t->user,prompt);
    a627_copy(t->answer,sizeof t->answer,reply);
    a627_record *b=m575_private(sizeof *b);
    if(!b) return false;
    bool ok=a627_crypt(true,h,b);
    if(ok && unlink(A627_TEMP) && errno!=ENOENT) ok=false;
    if(ok) {
        int f=open(A627_TEMP,O_CREAT|O_EXCL|O_WRONLY|O_NOFOLLOW,0600);
        ok=f>=0 && write(f,b,sizeof *b)==sizeof *b && !fsync(f);
        if(f>=0 && close(f)) ok=false;
        if(ok) ok=!rename(A627_TEMP,A627_FILE);
        if(!ok) (void)unlink(A627_TEMP);
    }
    free(b);
    return ok;
}
static bool a627_clear(void) {
    if(a627_cache) {
        m575_wipe(a627_cache,sizeof *a627_cache);
        free(a627_cache);
        a627_cache=NULL;
    }
    bool ok=!unlink(A627_TEMP) || errno==ENOENT;
    return (!unlink(A627_FILE) || errno==ENOENT) && ok;
}
