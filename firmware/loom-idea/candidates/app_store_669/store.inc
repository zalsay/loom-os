/* Only the launcher may initiate a request. A phone may propose a new
 * source but cannot change a running download or the saved source. */
#include "store.h"
extern bool loom_system_sha256(const unsigned char *,size_t,unsigned char [32]);
static char proposal[STORE_BASE_MAX+1];
static char expected_digest[65];
static int store_status;
static upload647 *store_body;
static bool abandoned;

static bool valid_base(const char *base) {
    char full[96], origin[96];
    if (!*base || strlen(base)>STORE_BASE_MAX || strpbrk(base,"?#%") ||
        base[strlen(base)-1]=='/') return false;
#ifdef LOOM606_HOST
    if (strncmp(base,"http://127.0.0.1:",17))
#endif
    if (strncmp(base,"https://",8)) return false;
    snprintf(full,sizeof full,"%s/catalog.json",base);
    return source668(full,origin);
}

static esp_err_t propose_store(httpd_req_t *req) {
    size_t n=req->content_len;
    char type[24], base[STORE_BASE_MAX+1]={0};
    if (!atomic_load(&ready)) return h643_error(req,503);
    if (strcmp(req->uri,"/loom/store") || req->method!=HTTP_POST ||
        !n || n>STORE_BASE_MAX || httpd_req_get_hdr_value_len(req,"Transfer-Encoding") ||
        httpd_req_get_hdr_value_str(req,"Content-Type",type,sizeof type)!=ESP_OK ||
        strcmp(type,"text/uri-list")) return h643_error(req,400);
    for (size_t pos=0;pos<n;) {
        int got=httpd_req_recv(req,base+pos,n-pos);
        if (got<=0 || (size_t)got>n-pos) return h643_error(req,400);
        pos+=(size_t)got;
    }
    if (strlen(base)!=n || !valid_base(base)) return h643_error(req,400);
    portENTER_CRITICAL(&mailbox);
    memcpy(proposal,base,sizeof proposal);
    portEXIT_CRITICAL(&mailbox);
    const char *msg="On the device open Tools > App Store > Online and tap Use store.";
    return h643_result(req,200,1,msg,strlen(msg));
}

static void store_worker(void *arg) {
    (void)arg;
    upload647 *pkg=h643_alloc(sizeof *pkg+OTA668_LIMIT+2);
    int result=pkg?fetch668(pkg):503;
    if (result==200) {
        pkg->raw[pkg->size]=0;
        bool app=expected_digest[0]!=0;
        if (!store_json(pkg->raw,pkg->size,app?"files":"apps")) result=422;
        if (app && result==200) {
            unsigned char hash[32];
            if (!loom_system_sha256((const unsigned char *)pkg->raw,pkg->size,hash)) result=503;
            else {
                char hex[65];
                for (int i=0;i<32;i++) snprintf(hex+2*i,3,"%02x",hash[i]);
                if (strcmp(hex,expected_digest)) result=422;
            }
        }
    }
    portENTER_CRITICAL(&mailbox);
    store_status=abandoned?0:result;
    if (store_status==200) { store_body=pkg; pkg=NULL; }
    portEXIT_CRITICAL(&mailbox);
    if (pkg) drop647(pkg);
    vTaskDelete(NULL);
}

void store_release(upload647 *body) { if (body) drop647(body); }

/* NULL: collect result, empty base: abandon, nonempty: start.
 * Only one worker owns link668 and expected_digest until completion. */
void store_request(store_view *view,const char *base,const char *digest) {
    if (!digest) {
        portENTER_CRITICAL(&mailbox);
        memcpy(view->base,proposal,sizeof proposal);
        proposal[0]=0;
        portEXIT_CRITICAL(&mailbox);
        uint32_t addr=atomic_load(&live_addr);
        const uint8_t *ip=(const uint8_t *)&addr;
        if (addr && atomic_load(&ready))
            snprintf(view->ip,sizeof view->ip,"%u.%u.%u.%u",ip[0],ip[1],ip[2],ip[3]);
        return;
    }
    bool start=base && *base;
    if (start && (!valid_base(base) || (*digest && (strlen(digest)!=64 ||
        strspn(digest,"0123456789abcdef")!=64)))) { view->status=400; return; }
    if (start && !atomic_load(&ready)) { view->status=503; return; }
    portENTER_CRITICAL(&mailbox);
    if (start && store_status==2) {
        view->status=409;
        portEXIT_CRITICAL(&mailbox);
        return;
    }
    upload647 *prior=store_body;
    store_body=NULL;
    if (start) {
        store_status=2;
        abandoned=false;
        ota668.bytes=0;
    } else if (base) {
        abandoned=true;
        if (store_status!=2) store_status=0;
    } else {
        view->body=prior;
        prior=NULL;
    }
    view->bytes=ota668.bytes;
    view->status=store_status;
    if (store_status!=2) store_status=0;
    portEXIT_CRITICAL(&mailbox);
    store_release(prior);
    if (!start) return;
    strcpy(expected_digest,digest);
    snprintf(link668,sizeof link668,"%s/%s.json",base,*digest?digest:"catalog");
    if (xTaskCreate(store_worker,"loom_store",14336,NULL,3,NULL)!=pdPASS) {
        portENTER_CRITICAL(&mailbox);
        store_status=0;
        portEXIT_CRITICAL(&mailbox);
        view->status=503;
    }
}
