/* Compiled into the STA listener. The HTTP task never calls Lua or LVGL. */
#include "bridge.h"
#ifndef LOOM606_HOST
#include "esp_timer.h"
#include "esp_random.h"
#include "esp_heap_caps.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#define h643_alloc(n) heap_caps_calloc(1,n,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT)
#endif

/* One per-boot write code, generated with the radio up, shown only by native UI.
 * No cookie, no key readback, no authorization input forwarded to App routes. */
static atomic_uint write_code;
unsigned h643_code(void) { return atomic_load(&write_code); }
static unsigned bad_codes;
static int64_t locked_until;
static int h643_config(const char *body,size_t n) {
    int64_t now=esp_timer_get_time();
    if(now<locked_until) return -429;
    unsigned code=h643_code();
    char prefix[12];
    snprintf(prefix,sizeof prefix,"c=%08u&",code);
    if(!code || n<=11 || memcmp(prefix,body,11)) {
        if(++bad_codes>=5) {
            locked_until=now+INT64_C(30000000);
            bad_codes=0;
        }
        return -403;
    }
    bad_codes=0;
    return loom_form_submit(body+11,n-11);
}

typedef struct {
    h643_input input;
    bool taken,answered;
    int status,format;
    size_t len;
    char response[H643_REPLY];
} h643_exchange;

static portMUX_TYPE mailbox=portMUX_INITIALIZER_UNLOCKED;
static h643_exchange *pending;
static uint32_t generation,serial;
static bool serving;

void h643_offline(void) {
    atomic_store(&ready,false);
    portENTER_CRITICAL(&mailbox);
    ++generation;
    pending=NULL;
    portEXIT_CRITICAL(&mailbox);
}

/* No allocation, blocking calls, or Lua operations inside the critical sections.
 * Only the HTTP task owns and frees an exchange. Closing an App invalidates
 * pending and partially received requests, even if the next App has the same ID. */
void h643_routes(bool active) {
    portENTER_CRITICAL(&mailbox);
    ++generation;
    serving=active;
    pending=NULL;
    portEXIT_CRITICAL(&mailbox);
}
bool h643_take(h643_input *dst) {
    portENTER_CRITICAL(&mailbox);
    bool ok=pending && !pending->taken && atomic_load(&ready);
    if(ok) {
        pending->taken=true;
        *dst=pending->input;
    }
    portEXIT_CRITICAL(&mailbox);
    return ok;
}
void h643_reply(uint32_t ticket,int status,int format,const char *data,size_t bytes) {
    portENTER_CRITICAL(&mailbox);
    if(pending && pending->taken && !pending->answered && pending->input.ticket==ticket) {
        if(bytes>H643_REPLY || format<1 || format>3 || !data) {
            status=500; format=1; data="App error"; bytes=9;
        }
        memcpy(pending->response,data,bytes);
        pending->len=bytes;
        pending->status=status;
        pending->format=format;
        pending->answered=true;
    }
    portEXIT_CRITICAL(&mailbox);
}

static esp_err_t h643_result(httpd_req_t *req,int status,int format,const char *body,size_t n) {
    const char *line=status==200?"200 OK":status==400?"400 Bad Request":
        status==403?"403 Forbidden":status==404?"404 Not Found":status==409?"409 Conflict":
        status==413?"413 Content Too Large":status==503?"503 Service Unavailable":
        status==504?"504 Gateway Timeout":"500 Internal Server Error";
    const char *type=format==3?"text/html; charset=utf-8":format==2?"application/json":"text/plain; charset=utf-8";
    if(httpd_resp_set_status(req,line)!=ESP_OK || httpd_resp_set_type(req,type)!=ESP_OK ||
       httpd_resp_set_hdr(req,"Cache-Control","no-store")!=ESP_OK ||
       httpd_resp_set_hdr(req,"X-Content-Type-Options","nosniff")!=ESP_OK ||
       httpd_resp_set_hdr(req,"Referrer-Policy","no-referrer")!=ESP_OK ||
       httpd_resp_set_hdr(req,"Content-Security-Policy",
         "sandbox; default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")!=ESP_OK)
        return ESP_FAIL;
    return httpd_resp_send(req,body,(ssize_t)n);
}
static esp_err_t h643_error(httpd_req_t *req,int status) {
    const char *body=status==404?"Not found":status==504?"App timed out":"Request unavailable";
    esp_err_t result=h643_result(req,status,1,body,strlen(body));
    /* Do not drain a rejected body into the next request. */
    return req->content_len?ESP_FAIL:result;
}

#define H643_BASE "/loom/apps/"
static esp_err_t h643_handle(httpd_req_t *req) {
    if(!atomic_load(&ready)) return h643_error(req,503);
    const char *uri=req->uri;
    bool post=req->method==HTTP_POST;
    size_t len=strlen(uri),bytes=req->content_len;
    if(len>H643_URI || strncmp(uri,H643_BASE,sizeof H643_BASE-1) ||
       (req->method!=HTTP_GET && !post) || (!post && bytes) ||
       httpd_req_get_hdr_value_len(req,"Transfer-Encoding")) return h643_error(req,400);
    if(bytes>H643_BODY) return h643_error(req,413);
    const char *id=uri+sizeof H643_BASE-1;
    const char *slash=strchr(id,'/');
    const char *end=uri+strcspn(uri,"?");
    if(!slash || slash<=id || slash>=end || slash-id>80 || end-slash<2 || end-slash>49 ||
       id[0]=='.') return h643_error(req,404);
    for(const char *p=id;p<end;p++) {
        char c=*p;
        if(c=='.' && p+1<slash && p[1]=='.') return h643_error(req,404);
        if(p!=slash && !(c>='a' && c<='z') && !(c>='0' && c<='9') && c!='-' &&
           !(p<slash && c=='.') && !(p>slash && (c=='_' || (c>='A' && c<='Z'))))
            return h643_error(req,404);
    }
    /* A custom header stops ordinary cross-site browser form submissions.
     * This is a public LAN API for non-sensitive data, not authentication. */
    if(post) {
        char target[81];
        if(httpd_req_get_hdr_value_str(req,"X-Loom-App",target,sizeof target)!=ESP_OK ||
           strlen(target)!=(size_t)(slash-id) || memcmp(target,id,slash-id)) return h643_error(req,403);
    }
    portENTER_CRITICAL(&mailbox);
    uint32_t current=generation;
    bool available=serving && !pending;
    portEXIT_CRITICAL(&mailbox);
    if(!available) return h643_error(req,404);
    h643_exchange *x=h643_alloc(sizeof *x);
    if(!x) return h643_error(req,503);
    x->input.post=post;
    memcpy(x->input.uri,uri,len+1);
    int64_t limit=esp_timer_get_time()+INT64_C(2500000);
    esp_err_t result=ESP_FAIL;
    while(x->input.bytes<bytes) {
        if(!atomic_load(&ready) || esp_timer_get_time()>=limit) goto done;
        size_t left=bytes-x->input.bytes;
        int got=httpd_req_recv(req,x->input.body+x->input.bytes,left);
        if(got<=0 || (size_t)got>left) goto done;
        x->input.bytes+=got;
    }
    portENTER_CRITICAL(&mailbox);
    if(atomic_load(&ready) && serving && current==generation && !pending) {
        if(!++serial) ++serial;
        x->input.ticket=serial;
        pending=x;
    }
    portEXIT_CRITICAL(&mailbox);
    limit=esp_timer_get_time()+INT64_C(1200000);
    for(;;) {
        bool expired=esp_timer_get_time()>=limit;
        portENTER_CRITICAL(&mailbox);
        bool closed=pending!=x || !atomic_load(&ready);
        bool finished=closed || expired || x->answered;
        if(finished && pending==x) pending=NULL;
        portEXIT_CRITICAL(&mailbox);
        if(finished) {
            if(closed || !x->answered) result=h643_error(req,closed?503:504);
            else result=h643_result(req,x->status,x->format,x->response,x->len);
            break;
        }
        vTaskDelay(pdMS_TO_TICKS(10)+1);
    }
done:
    m575_wipe(x,sizeof *x);
    free(x);
    return result;
}
