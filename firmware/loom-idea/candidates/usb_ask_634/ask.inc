/* USB-only, versioned diagnostic. One slot; the Iris worker never waits for
 * inference and never receives a handle to a screen or Lua App request. */
enum { Q634_HEADER=36, Q634_REPLY=28, Q634_MAX=512, Q634_SIG=64,
       Q634_HELLO=0, Q634_ASK=1, Q634_READ=2, Q634_CLOSE=3,
       Q634_IDLE=0, Q634_WAIT=1, Q634_OK=2, Q634_ERROR=3, Q634_BUSY=4, Q634_CLOSED=5 };
static atomic_flag q634_guard=ATOMIC_FLAG_INIT;
static struct {
    uint32_t serial;
    int64_t expires;
    uint8_t ref[32]; /* boot, USB session, serial, per-client random handle */
    a627_job *job;
} q634;

extern bool loom634_connected(uint64_t boot,uint32_t session);

static uint64_t q634_get(const uint8_t *p,unsigned n) {
    uint64_t value=0;
    for(unsigned i=0;i<n;i++) value|=((uint64_t)p[i])<<(i*8);
    return value;
}
static void q634_put(uint8_t *p,uint64_t v,unsigned n) {
    for(unsigned i=0;i<n;i++) p[i]=(uint8_t)(v>>(i*8));
}
static bool q634_text(const uint8_t *s,size_t n) {
    bool visible=false;
    for(size_t i=0;i<n;) {
        uint8_t b=s[i++];
        if(b<128) {
            if(b==' ' || b=='\n' || b=='\r' || b=='\t') continue;
            if(b<32 || b==127) return false;
        } else {
            unsigned k=b<0xe0?1:b<0xf0?2:3;
            if(b<0xc2 || b>0xf4 || k>n-i ||
               (b==0xe0 && s[i]<0xa0) || (b==0xed && s[i]>=0xa0) ||
               (b==0xf0 && s[i]<0x90) || (b==0xf4 && s[i]>=0x90)) return false;
            while(k--) if((s[i++]&0xc0)!=0x80) return false;
        }
        visible=true;
    }
    return visible;
}

static void q634_close(void) {
    a627_detach(&q634.job);
    m575_wipe(q634.ref,sizeof q634.ref);
    q634.expires=0;
}
static void q634_cleanup(void) {
    if(q634.job && (esp_timer_get_time()>=q634.expires ||
       !loom634_connected(q634_get(q634.ref,8),(uint32_t)q634_get(q634.ref+8,4)))) q634_close();
}
/* app_main periodically reaps abandoned replies, even if USB never returns. */
void loom634_reap(void) {
    if(atomic_flag_test_and_set(&q634_guard)) return;
    q634_cleanup();
    atomic_flag_clear(&q634_guard);
}

static esp_err_t q634_dispatch(uint64_t boot,uint32_t session,const uint8_t *p,size_t n,
                             uint8_t *out,size_t cap,size_t *used) {
    if(n<4 || memcmp(p,"LQ1",3) || cap<Q634_REPLY) return ESP_ERR_INVALID_SIZE;
    q634_cleanup();
    if(!boot || !session || !loom634_connected(boot,session)) return ESP_ERR_INVALID_STATE;
    memset(out,0,Q634_REPLY);
    memcpy(out,"LQ1",3);
    q634_put(out+4,boot,8);
    q634_put(out+12,session,4);
    size_t size=Q634_REPLY;
    if(p[3]==Q634_HELLO && n==4) {
        if(q634.serial==UINT32_MAX) return ESP_ERR_INVALID_STATE;
        out[3]=q634.job?Q634_BUSY:Q634_IDLE;
        q634_put(out+16,q634.serial+1,4);
    } else {
        if(n<Q634_HEADER || q634_get(p+4,8)!=boot || q634_get(p+12,4)!=session)
            return ESP_ERR_INVALID_STATE;
        uint32_t id=(uint32_t)q634_get(p+16,4);
        q634_put(out+16,id,4);
        if(p[3]==Q634_ASK) {
            if(!id || q634.job || id!=q634.serial+1 || n<=Q634_HEADER+Q634_SIG ||
               n>Q634_HEADER+Q634_SIG+Q634_MAX) return ESP_ERR_INVALID_ARG;
            size_t len=n-Q634_HEADER-Q634_SIG;
            if(!q634_text(p+Q634_HEADER,len) || !q634_verify(p,n-Q634_SIG,p+n-Q634_SIG))
                return ESP_ERR_INVALID_ARG;
            char *text=m575_private(len+1);
            if(!text) return ESP_ERR_NO_MEM;
            memcpy(text,p+Q634_HEADER,len);
            text[len]=0;
            bool live=loom634_connected(boot,session);
            if(live) {
                q634.serial=id; /* consume even when another caller already owns the worker */
                q634.job=a627_submit(text,false,false);
            }
            m575_wipe(text,len+1);
            free(text);
            if(!live) return ESP_ERR_INVALID_STATE;
            if(q634.job) {
                memcpy(q634.ref,p+4,sizeof q634.ref);
                q634.expires=esp_timer_get_time()+INT64_C(120000000);
                out[3]=Q634_WAIT;
            } else out[3]=Q634_BUSY;
        } else {
            if(!q634.job || memcmp(q634.ref,p+4,sizeof q634.ref)) return ESP_ERR_INVALID_STATE;
            if(p[3]==Q634_CLOSE && n==Q634_HEADER) {
                q634_close();
                out[3]=Q634_CLOSED;
            } else if(p[3]==Q634_READ && n==Q634_HEADER+2) {
                size_t offset=(size_t)q634_get(p+Q634_HEADER,2);
                a627_job *j=q634.job;
                bool done=atomic_load(&j->done);
                q634_put(out+20,atomic_load(&j->progress),4);
                if(!done) {
                    if(offset) return ESP_ERR_INVALID_ARG;
                    out[3]=Q634_WAIT;
                } else {
                    const char *answer=j->error?j->error:j->reply;
                    size_t total=strlen(answer);
                    if(!total || total>3072 || offset>=total || cap<=size) return ESP_ERR_INVALID_SIZE;
                    size_t chunk=total-offset;
                    if(chunk>768) chunk=768;
                    if(chunk>cap-size) chunk=cap-size;
                    out[3]=j->error?Q634_ERROR:Q634_OK;
                    q634_put(out+24,offset,2);
                    q634_put(out+26,total,2);
                    memcpy(out+size,answer+offset,chunk);
                    size+=chunk;
                }
            } else return ESP_ERR_INVALID_ARG;
        }
    }
    *used=size;
    return ESP_OK;
}
esp_err_t loom634_rpc(uint64_t boot,uint32_t session,const uint8_t *p,size_t n,
                      uint8_t *out,size_t cap,size_t *used) {
    if(!used || !p || !out) return ESP_ERR_INVALID_ARG;
    *used=0;
    if(atomic_flag_test_and_set(&q634_guard)) return ESP_ERR_INVALID_STATE;
    esp_err_t result=q634_dispatch(boot,session,p,n,out,cap,used);
    atomic_flag_clear(&q634_guard);
    return result;
}
