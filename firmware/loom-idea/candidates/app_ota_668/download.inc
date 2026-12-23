/* A new link is inert until the launcher approves its exact revision.
 * One background task owns the URL while downloading. Never send profile
 * credentials or reuse a model connection for package downloads. */
#include "ota.h"
#ifndef LOOM606_HOST
#include "esp_http_client.h"
#include "esp_crt_bundle.h"
extern esp_http_client_handle_t __real_esp_http_client_init(const esp_http_client_config_t *);
extern esp_err_t __real_esp_http_client_cleanup(esp_http_client_handle_t);
#endif

enum { OTA668_LIMIT=65536, OTA668_URL=768 };
static ota668_view ota668;
static char link668[OTA668_URL+1];

static bool source668(const char *url, char *source) {
    unsigned scheme = !strncmp(url,"https://",8) ? 8 : !strncmp(url,"http://",7) ? 7 : 0;
    if (!scheme || strpbrk(url,"\\#")) return false;
    const char *host=url+scheme, *path=strchr(host,'/');
    if (!path || path==host || !path[1] || path-url >= sizeof ota668.source) return false;
    for (const unsigned char *s=(const unsigned char *)url; *s; ++s)
        if (*s<=32 || *s>=127) return false;
    size_t n=strspn(host,"0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz.-");
    if (!n || host[0]=='.' || host[n-1]=='.') return false;
    const char *p=host+n;
    if (*p==':') {
        unsigned port=0;
        while (++p<path) {
            if (*p<'0' || *p>'9' || (port=port*10+(*p-'0'))>65535) return false;
        }
        if (!port) return false;
    }
    if (p!=path) return false;
    memcpy(source,url,path-url);
    source[path-url]=0;
    return true;
}

static esp_err_t queue668(httpd_req_t *req) {
    size_t n=req->content_len;
    char type[24];
    if (!atomic_load(&ready)) return h643_error(req,503);
    if (strcmp(req->uri,"/loom/ota") || req->method!=HTTP_POST || !n ||
        httpd_req_get_hdr_value_len(req,"Transfer-Encoding") ||
        httpd_req_get_hdr_value_str(req,"Content-Type",type,sizeof type)!=ESP_OK ||
        strcmp(type,"text/uri-list")) return h643_error(req,400);
    if (n>OTA668_URL) return h643_error(req,413);
    char url[OTA668_URL+1]={0};
    int64_t until=esp_timer_get_time()+INT64_C(4000000);
    for (size_t pos=0;pos<n;) {
        int got=httpd_req_recv(req,url+pos,n-pos);
        if (got<=0 || (size_t)got>n-pos || esp_timer_get_time()>=until) return h643_error(req,400);
        pos+=(size_t)got;
    }
    ota668_view next={.status=1};
    int code=400;
    const char *message="Use a direct HTTP or HTTPS App URL without credentials.";
    if (strlen(url)==n && source668(url,next.source)) {
        portENTER_CRITICAL(&mailbox);
        bool busy=ota668.status==2;
        if (!busy) {
            next.revision=ota668.revision+1;
            if (!next.revision) next.revision=1;
            memcpy(link668,url,sizeof url);
            ota668=next;
        }
        portEXIT_CRITICAL(&mailbox);
        code=busy?409:200;
        message=busy?"A download is running. Try again when it finishes.":
            "Link ready. On the device open Tools > Install > OTA Online and tap Download.";
    }
    m575_wipe(url,sizeof url);
    return h643_result(req,code,1,message,strlen(message));
}

static int fetch668(upload647 *pkg) {
    esp_http_client_config_t cfg={
        .url=link668,.method=HTTP_METHOD_GET,.timeout_ms=8000,
        .disable_auto_redirect=true,.crt_bundle_attach=esp_crt_bundle_attach
    };
    const int64_t until=esp_timer_get_time()+INT64_C(30000000);
    esp_http_client_handle_t client=__real_esp_http_client_init(&cfg);
    if (!client) return 502;
    int result=502;
    if (esp_http_client_set_header(client,"Accept-Encoding","identity")!=ESP_OK ||
        esp_http_client_open(client,0)!=ESP_OK) goto done;
    int64_t size=esp_http_client_fetch_headers(client);
    int http=esp_http_client_get_status_code(client);
    if (http>=300 && http<400) { result=302; goto done; }
    if (http!=200 || size<0) goto done;
    if (size>OTA668_LIMIT) { result=413; goto done; }
    for (;;) {
        if (!atomic_load(&ready) || esp_timer_get_time()>=until) { result=504; break; }
        size_t space=OTA668_LIMIT+1-pkg->size;
        int n=esp_http_client_read(client,pkg->raw+pkg->size,space>2048?2048:(int)space);
        if (n<0) break;
        if (!n) {
            if (esp_http_client_is_complete_data_received(client) && (!size || size==(int64_t)pkg->size))
                result=pkg->size?200:422;
            break;
        }
        pkg->size+=(size_t)n;
        if (pkg->size>OTA668_LIMIT) { result=413; break; }
        portENTER_CRITICAL(&mailbox);
        ota668.bytes=pkg->size;
        portEXIT_CRITICAL(&mailbox);
    }
done:
    __real_esp_http_client_cleanup(client);
    return result;
}

static void worker668(void *unused) {
    (void)unused;
    upload647 *pkg=h643_alloc(sizeof *pkg+OTA668_LIMIT+2);
    int result=pkg?fetch668(pkg):503;
    char id[81]={0};
    if (result==200) result=submit668(pkg,id); /* consumes pkg, even on timeout */
    else if (pkg) drop647(pkg);
    portENTER_CRITICAL(&mailbox);
    memcpy(ota668.id,id,sizeof id);
    ota668.status=result;
    portEXIT_CRITICAL(&mailbox);
    vTaskDelete(NULL);
}

void ota668_snapshot(ota668_view *view,uint32_t start_revision) {
    portENTER_CRITICAL(&mailbox);
    bool start=start_revision && start_revision==ota668.revision &&
        ota668.status!=2 && ota668.status!=200 && ota668.status!=409;
    if (start) {
        ota668.status=atomic_load(&ready)?2:503;
        ota668.bytes=0;
        start=ota668.status==2;
    }
    *view=ota668;
    portEXIT_CRITICAL(&mailbox);
    if (!view->status && atomic_load(&ready)) {
        uint32_t addr=atomic_load(&live_addr);
        const uint8_t *ip=(const uint8_t *)&addr;
        if (addr) snprintf(view->source,sizeof view->source,"http://%u.%u.%u.%u",ip[0],ip[1],ip[2],ip[3]);
    }
    if (start && xTaskCreate(worker668,"loom_app_ota",14336,NULL,3,NULL)!=pdPASS) {
        portENTER_CRITICAL(&mailbox);
        view->status=ota668.status=503;
        portEXIT_CRITICAL(&mailbox);
    }
}
