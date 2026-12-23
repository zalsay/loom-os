/* Native route/lifecycle fixture: fake SDK calls, no sockets or radio. */
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>

typedef int esp_err_t;
enum { ESP_OK=0, ESP_ERR_INVALID_STATE=-1, ESP_FAIL=-2,
       HTTPD_404_NOT_FOUND=404, HTTPD_400_BAD_REQUEST=400 };
typedef enum {HTTP_GET, HTTP_HEAD, HTTP_POST} httpd_method_t;
typedef void *httpd_handle_t;
struct ifreq { char ifr_name[8]; };
typedef struct {unsigned id;} esp_netif_t;
typedef struct {int ignored;} wifi_ap_record_t;
typedef struct {struct {uint32_t addr;} ip;} esp_netif_ip_info_t;
typedef struct {const char *uri; httpd_method_t method; unsigned content_len; int has_encoding;} httpd_req_t;
typedef struct {
    unsigned server_port, max_uri_handlers, max_open_sockets, backlog_conn, recv_wait_timeout, send_wait_timeout;
    struct ifreq *if_name;
    int keep_alive_enable;
    void *uri_match_fn;
} httpd_config_t;
typedef struct {
    const char *uri;
    httpd_method_t method;
    esp_err_t (*handler)(httpd_req_t *);
} httpd_uri_t;
#define HTTPD_DEFAULT_CONFIG() ((httpd_config_t){.server_port=80})
static esp_netif_t st={1}, ap={2};
static bool net_up, assoc, fail_start, fail_second_registration, fail_stop;
static unsigned starts, stops, count, status;
static const char *sent;
static size_t sent_len;
static uint32_t ip;
static httpd_uri_t regs[2];

static esp_netif_t *esp_netif_get_handle_from_ifkey(const char *key) { assert(!strcmp(key,"WIFI_STA_DEF")); return &st; }
static bool esp_netif_is_netif_up(esp_netif_t *n) { assert(n==&st); return net_up; }
static esp_err_t esp_wifi_sta_get_ap_info(wifi_ap_record_t *r) { assert(r); return assoc?ESP_OK:ESP_FAIL; }
static esp_err_t esp_netif_get_ip_info(esp_netif_t *n, esp_netif_ip_info_t *l) {assert(n==&st); l->ip.addr=ip; return ESP_OK;}
static esp_err_t esp_netif_get_netif_impl_name(esp_netif_t *n, char *s) {assert(n==&st); strcpy(s,"st1"); return ESP_OK;}
static esp_err_t httpd_start(httpd_handle_t *h, const httpd_config_t *conf)
{
    assert(conf->if_name && !strcmp(conf->if_name->ifr_name,"st1"));
    assert(!conf->uri_match_fn && conf->server_port==80 && conf->max_uri_handlers==2);
    starts++;
    if (fail_start) return ESP_FAIL;
    *h=&st;
    return ESP_OK;
}
static esp_err_t httpd_stop(httpd_handle_t h) {assert(h==&st); stops++; if (fail_stop) return ESP_FAIL; count=0; return ESP_OK;}
static esp_err_t httpd_register_uri_handler(httpd_handle_t h, const httpd_uri_t *u)
{
    assert(h==&st && u->handler && count<2 && !strcmp(u->uri,"/loom/config"));
    if (count==1 && fail_second_registration) return ESP_FAIL;
    regs[count++]=*u;
    return ESP_OK;
}
static unsigned httpd_req_get_hdr_value_len(httpd_req_t *r, const char *name)
    {assert(!strcmp(name,"Transfer-Encoding")); return r->has_encoding;}
static esp_err_t httpd_resp_set_status(httpd_req_t *r, const char *s)
    {(void)r; assert(!strcmp(s,"503 Service Unavailable")); status=503; return ESP_OK;}
static esp_err_t httpd_resp_set_type(httpd_req_t *r, const char *s)
    {(void)r; assert(!strcmp(s,"text/html; charset=utf-8")); status=200; return ESP_OK;}
static esp_err_t httpd_resp_send_err(httpd_req_t *r, int code, const char *s)
    {(void)r; assert(!s); status=code; sent=NULL; sent_len=0; return ESP_OK;}
static esp_err_t httpd_resp_send(httpd_req_t *r, const char *s, ssize_t n)
    {(void)r; sent=s; sent_len=(size_t)n; return ESP_OK;}

#include "sta_static.c"

int main(void)
{
    assert(loom_config_static_sta_ready(NULL)==ESP_ERR_INVALID_STATE);
    assert(loom_config_static_sta_ready(&ap)==ESP_ERR_INVALID_STATE);
    assert(loom_config_static_sta_ready(&st)==ESP_ERR_INVALID_STATE);
    net_up=true;
    assert(loom_config_static_sta_ready(&st)==ESP_ERR_INVALID_STATE);
    assoc=true;
    assert(loom_config_static_sta_ready(&st)==ESP_ERR_INVALID_STATE);
    assert(starts==0);
    ip=0x0200000a;
    fail_start=true;
    assert(loom_config_static_sta_ready(&st)==ESP_FAIL && !listener);
    fail_start=false;
    fail_second_registration=true;
    assert(loom_config_static_sta_ready(&st)==ESP_FAIL && !listener && !ready && stops==1);
    fail_second_registration=false;
    assert(loom_config_static_sta_ready(&st)==ESP_OK && starts==3 && count==2 && ready);
    assert(loom_config_static_sta_ready(&st)==ESP_OK && starts==3);
    assert(regs[0].method==HTTP_GET && regs[1].method==HTTP_HEAD);
    httpd_req_t request={.uri="/loom/config",.method=HTTP_GET};
    assert(regs[0].handler(&request)==ESP_OK && status==200 && sent && sent_len==sizeof(loom_public_config_page));
    request.method=HTTP_HEAD;
    assert(regs[1].handler(&request)==ESP_OK && status==200 && !sent && sent_len==sizeof(loom_public_config_page));
    request.method=HTTP_POST;
    assert(regs[0].handler(&request)==ESP_OK && status==404 && !sent);
    request.method=HTTP_GET;
    request.uri="/loom/config?ignored=1";
    assert(regs[0].handler(&request)==ESP_OK && status==404 && !sent);
    request.uri="/loom/config";
    request.content_len=1;
    assert(regs[0].handler(&request)==ESP_OK && status==400 && !sent);
    request.content_len=0;
    request.has_encoding=1;
    assert(regs[0].handler(&request)==ESP_OK && status==400 && !sent);
    request.has_encoding=0;
    fail_stop=true;
    assert(loom_config_static_sta_lost()==ESP_FAIL && !ready);
    assert(regs[0].handler(&request)==ESP_OK && status==503 && !sent && !sent_len);
    fail_stop=false;
    assert(loom_config_static_sta_lost()==ESP_OK && !ready && !listener);
    assert(loom_config_static_sta_ready(&st)==ESP_OK);
    ip=0x0300000a;
    assert(loom_config_static_sta_ready(&st)==ESP_OK && starts==5 && count==2);
    net_up=false;
    assert(loom_config_static_sta_ready(&st)==ESP_ERR_INVALID_STATE && !ready && !listener);
    puts("PASS STA gate, no fallback bind, GET and HEAD only, disconnect/lease change, failure cleanup.");
    return 0;
}
