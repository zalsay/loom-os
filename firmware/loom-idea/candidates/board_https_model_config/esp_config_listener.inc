/* This unit is dormant until the authorized STA/credential owner wires it.
 * Include after config_request.inc. Never call from app boot, Vibe or HTTP
 * plaintext code. The caller serializes the lifecycle, verifies the board
 * identity for its current STA IP and trustworthy clock, holds the vetted
 * credential objects until stop returns, and uses the single storage worker
 * to commit forms. It performs no credential enrollment or data I/O itself. */
#include <stdatomic.h>
#include <stdlib.h>
#include "esp_https_server.h"
#include "esp_netif.h"
#include "esp_wifi.h"
#include "lwip/sockets.h"

#if defined(CONFIG_ESP_TLS_SERVER_MIN_AUTH_MODE_OPTIONAL)
#error "Loom browser configuration must use required client certificates"
#endif
#if !defined(CONFIG_MBEDTLS_HAVE_TIME_DATE)
#error "Loom browser configuration requires X.509 validity date verification in the SDK"
#endif

typedef l616_commit_result (*loom_commit_in_worker)(const char *,size_t);
typedef struct {
    const uint8_t *server_cert;
    size_t server_cert_len;
    const uint8_t *model_config_client_ca;
    size_t model_config_client_ca_len;
    const esp_key_config_t *server_key;
    /* IPv4 SAN identity and current certificate validity were both checked
       by the provisioning owner before this component is invoked. */
    uint32_t valid_for_ip;
    bool trusted_clock;
    const char *page;
    size_t page_len;
    loom_commit_in_worker commit;
} loom_https_vetted_setup;

static httpd_handle_t loom_https_handle;
static struct ifreq loom_https_bound;
static char loom_https_host[16];
static const loom_https_vetted_setup *loom_https_setup;
static _Atomic bool loom_https_ready;

static esp_err_t loom_https_headers(httpd_req_t *req) {
    if(httpd_resp_set_type(req,"text/html; charset=utf-8")!=ESP_OK ||
       httpd_resp_set_hdr(req,"Cache-Control","no-store")!=ESP_OK ||
       httpd_resp_set_hdr(req,"X-Content-Type-Options","nosniff")!=ESP_OK ||
       httpd_resp_set_hdr(req,"Referrer-Policy","no-referrer")!=ESP_OK ||
       httpd_resp_set_hdr(req,"Content-Security-Policy",
           "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")!=ESP_OK)
        return ESP_FAIL;
    return ESP_OK;
}

static esp_err_t loom_https_reply(httpd_req_t *req,const char *status,const char *body) {
    if(httpd_resp_set_status(req,status)!=ESP_OK) return ESP_FAIL;
    return httpd_resp_sendstr(req,body);
}

static esp_err_t loom_https_on_request(httpd_req_t *req) {
    if(loom_https_headers(req)!=ESP_OK) return ESP_FAIL;
    if(!atomic_load_explicit(&loom_https_ready,memory_order_acquire) || req->handle!=loom_https_handle)
        return loom_https_reply(req,"503 Service Unavailable","Unavailable");
    /* This callback is registered only on the mTLS-required listener below.
       ESP-TLS completes client CA verification before HTTP parsing. */
    char host[sizeof loom_https_host];
    if(strcmp(req->uri,LOOM_CONFIG_PATH) || httpd_req_get_hdr_value_str(req,"Host",host,sizeof host)!=ESP_OK ||
       strcmp(host,loom_https_host)) return loom_https_reply(req,"404 Not Found","Not found");
    if(httpd_req_get_hdr_value_len(req,"Transfer-Encoding"))
        return loom_https_reply(req,"400 Bad Request","Invalid content");
    if(req->method==HTTP_GET || req->method==HTTP_HEAD) {
        if(req->content_len) return loom_https_reply(req,"400 Bad Request","Unexpected content");
        return httpd_resp_send(req,req->method==HTTP_HEAD ? NULL : loom_https_setup->page,
                               (ssize_t)loom_https_setup->page_len);
    }
    char origin[8+sizeof loom_https_host], type[sizeof LOOM_CONFIG_FORM_TYPE];
    if(req->method!=HTTP_POST ||
       httpd_req_get_hdr_value_str(req,"Origin",origin,sizeof origin)!=ESP_OK ||
       httpd_req_get_hdr_value_str(req,"Content-Type",type,sizeof type)!=ESP_OK ||
       !loom_form_write_allowed(true,req->uri,loom_https_host,host,origin,type))
        return loom_https_reply(req,"403 Forbidden","Save not authorized");
    const size_t n=req->content_len;
    if(!n || n>LOOM_CONFIG_FORM_MAX) return loom_https_reply(req,"400 Bad Request","Invalid content");
    char *body=malloc(n);
    if(!body) return loom_https_reply(req,"503 Service Unavailable","Unavailable");
    size_t left=n;
    /* One bounded receive deadline across the whole body. No auto retries of a
       timeout, and connection is closed on any receive failure. */
    const TickType_t start=xTaskGetTickCount();
    while(left && (TickType_t)(xTaskGetTickCount()-start)<pdMS_TO_TICKS(2500)) {
        const int got=httpd_req_recv(req,body+(n-left),left);
        if(got<=0 || (size_t)got>left) break;
        left-=(size_t)got;
    }
    l616_commit_result result=L616_INVALID;
    if(!left && (TickType_t)(xTaskGetTickCount()-start)<pdMS_TO_TICKS(2500) &&
       atomic_load_explicit(&loom_https_ready,memory_order_acquire))
        result=loom_https_setup->commit(body,n);
    m575_wipe(body,n);
    free(body);
    if(left) return ESP_FAIL;
    switch(result) {
    case L616_SAVED:
        return loom_https_reply(req,"200 OK","Saved. <a href='/loom/config'>Back to AI Model</a>");
    case L616_UNCHANGED:
        return loom_https_reply(req,"200 OK","Settings unchanged. <a href='/loom/config'>Back to AI Model</a>");
    case L616_KEY_REQUIRED:
        return loom_https_reply(req,"409 Conflict","Enter the API key for this provider and address.");
    case L616_STORAGE_UNAVAILABLE:
        return loom_https_reply(req,"503 Service Unavailable","Model storage is unavailable.");
    case L616_WRITE_FAILED:
    case L616_READ_FAILED:
        return loom_https_reply(req,"500 Internal Server Error","Could not save model settings.");
    default:
        return loom_https_reply(req,"422 Unprocessable Content","Check the provider, address, model, thinking depth and API key.");
    }
}

static esp_err_t loom_https_stop(void) {
    atomic_store_explicit(&loom_https_ready,false,memory_order_release);
    if(!loom_https_handle) return ESP_OK;
    const esp_err_t err=httpd_ssl_stop(loom_https_handle);
    if(err==ESP_OK) {
        loom_https_handle=NULL;
        loom_https_setup=NULL;
    }
    return err;
}

static esp_err_t loom_https_start(esp_netif_t *sta,const loom_https_vetted_setup *setup) {
    if(loom_https_handle) return ESP_ERR_INVALID_STATE;
    esp_netif_ip_info_t ip={0};
    wifi_ap_record_t ap={0};
    if(!setup || !setup->server_cert || !setup->server_cert_len || !setup->server_key ||
       !setup->model_config_client_ca || !setup->model_config_client_ca_len || !setup->commit ||
       !setup->trusted_clock ||
       !setup->page || !setup->page_len || setup->page_len>4096 || !sta ||
       sta!=esp_netif_get_handle_from_ifkey("WIFI_STA_DEF") || !esp_netif_is_netif_up(sta) ||
       esp_wifi_sta_get_ap_info(&ap)!=ESP_OK || esp_netif_get_ip_info(sta,&ip)!=ESP_OK ||
       !ip.ip.addr || ip.ip.addr!=setup->valid_for_ip ||
       !esp_ip4addr_ntoa(&ip.ip,loom_https_host,sizeof loom_https_host)) return ESP_ERR_INVALID_STATE;
    memset(&loom_https_bound,0,sizeof loom_https_bound);
    if(esp_netif_get_netif_impl_name(sta,loom_https_bound.ifr_name)!=ESP_OK || !loom_https_bound.ifr_name[0])
        return ESP_ERR_INVALID_STATE;
    httpd_ssl_config_t cfg=HTTPD_SSL_CONFIG_DEFAULT();
    cfg.httpd.if_name=&loom_https_bound; /* No fallback to another interface. */
    cfg.httpd.max_uri_handlers=3;
    cfg.httpd.max_open_sockets=2;
    cfg.httpd.backlog_conn=2;
    cfg.httpd.recv_wait_timeout=2;
    cfg.httpd.send_wait_timeout=2;
    cfg.tls_handshake_timeout_ms=4000;
    cfg.tls_version=ESP_TLS_VER_TLS_1_2; /* The sealed S31 SDK supports TLS 1.2. */
    cfg.transport_mode=HTTPD_SSL_TRANSPORT_SECURE;
    cfg.session_tickets=false;
    cfg.servercert=setup->server_cert;
    cfg.servercert_len=setup->server_cert_len;
    cfg.server_key=setup->server_key;
    cfg.cacert_pem=setup->model_config_client_ca;
    cfg.cacert_len=setup->model_config_client_ca_len;
    esp_err_t err=httpd_ssl_start(&loom_https_handle,&cfg);
    if(err!=ESP_OK) return err;
    loom_https_setup=setup;
    const httpd_method_t ops[]={HTTP_GET,HTTP_HEAD,HTTP_POST};
    for(size_t i=0;i<sizeof ops/sizeof *ops;i++) {
        const httpd_uri_t uri={.uri=LOOM_CONFIG_PATH,.method=ops[i],.handler=loom_https_on_request};
        err=httpd_register_uri_handler(loom_https_handle,&uri);
        if(err!=ESP_OK) {
            const esp_err_t stopped=loom_https_stop();
            return stopped==ESP_OK ? err : stopped;
        }
    }
    atomic_store_explicit(&loom_https_ready,true,memory_order_release);
    return ESP_OK;
}
