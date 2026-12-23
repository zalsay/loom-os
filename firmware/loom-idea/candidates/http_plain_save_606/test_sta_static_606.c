#define LOOM606_HOST 1
/* Host test for sta_static_606.c POST handler. Fake SDK, no sockets. */
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>
#include <stdlib.h>
#include <fcntl.h>
#include <unistd.h>

typedef int esp_err_t;
typedef unsigned TickType_t;
enum { ESP_OK=0, ESP_ERR_INVALID_STATE=-1, ESP_FAIL=-2,
       HTTPD_404_NOT_FOUND=404, HTTPD_400_BAD_REQUEST=400,
       HTTPD_500_INTERNAL_SERVER_ERROR=500, HTTPD_422_UNPROCESSABLE_CONTENT=422,
       HTTPD_409_CONFLICT=409, HTTPD_503_SERVICE_UNAVAILABLE=503 };
typedef enum {HTTP_GET, HTTP_HEAD, HTTP_POST} httpd_method_t;
typedef void *httpd_handle_t;
struct ifreq { char ifr_name[8]; };
typedef struct {unsigned id;} esp_netif_t;
typedef struct {int ignored;} wifi_ap_record_t;
typedef struct {struct {uint32_t addr;} ip;} esp_netif_ip_info_t;
typedef struct {
    const char *uri; httpd_method_t method; unsigned content_len;
    int has_encoding; const char *content_type;
    const char *body;
} httpd_req_t;
typedef struct {
    unsigned stack_size, server_port, max_uri_handlers, max_open_sockets, backlog_conn, recv_wait_timeout, send_wait_timeout;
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

/* Fake SDK state */
static esp_netif_t st={1};
static bool net_up, assoc, fail_start, fail_second_registration, fail_stop;
static unsigned starts, stops, count, status;
static const char *sent;
static size_t sent_len;
static uint32_t ip;
static httpd_uri_t regs[4];


static esp_netif_t *esp_netif_get_handle_from_ifkey(const char *key) { assert(!strcmp(key,"WIFI_STA_DEF")); return &st; }
static bool esp_netif_is_netif_up(esp_netif_t *n) { assert(n==&st); return net_up; }
static esp_err_t esp_wifi_sta_get_ap_info(wifi_ap_record_t *r) { assert(r); return assoc?ESP_OK:ESP_FAIL; }
static esp_err_t esp_netif_get_ip_info(esp_netif_t *n, esp_netif_ip_info_t *l) {assert(n==&st); l->ip.addr=ip; return ESP_OK;}
static esp_err_t esp_netif_get_netif_impl_name(esp_netif_t *n, char *s) {assert(n==&st); strcpy(s,"st1"); return ESP_OK;}
static esp_err_t httpd_start(httpd_handle_t *h, const httpd_config_t *conf)
{
    assert(conf->if_name && !strcmp(conf->if_name->ifr_name,"st1"));
    assert(!conf->uri_match_fn && conf->server_port==80);
    starts++;
    if (fail_start) return ESP_FAIL;
    *h=&st;
    return ESP_OK;
}
static esp_err_t httpd_stop(httpd_handle_t h) {assert(h==&st); stops++; if (fail_stop) return ESP_FAIL; count=0; return ESP_OK;}
static esp_err_t httpd_register_uri_handler(httpd_handle_t h, const httpd_uri_t *u)
{
    assert(h==&st && u->handler && count<4 && !strcmp(u->uri,"/loom/config"));
    if (count==1 && fail_second_registration) return ESP_FAIL;
    regs[count++]=*u;
    return ESP_OK;
}
static unsigned httpd_req_get_hdr_value_len(httpd_req_t *r, const char *name)
    { assert(!strcmp(name,"Transfer-Encoding")); return r->has_encoding; }
static esp_err_t httpd_resp_set_status(httpd_req_t *r, const char *s)
    {(void)r; status=atoi(s); return ESP_OK;}
static esp_err_t httpd_resp_set_type(httpd_req_t *r, const char *s)
    {(void)r; assert(!strcmp(s,"text/html; charset=utf-8")); return ESP_OK;}
static esp_err_t httpd_resp_send_err(httpd_req_t *r, int code, const char *s)
    {(void)r; (void)s; status=code; sent=NULL; sent_len=0; return ESP_OK;}
static esp_err_t httpd_resp_send(httpd_req_t *r, const char *s, ssize_t n)
    {
    static char reply[150];
    sent=s;
    sent_len=(size_t)n;
    if(r->method==HTTP_POST && s) {
        assert(sent_len<sizeof reply);
        memcpy(reply,s,sent_len);
        reply[sent_len]=0;
        sent=reply;
    }
    return ESP_OK;
}
static esp_err_t httpd_resp_set_hdr(httpd_req_t *r, const char *name, const char *value)
    {(void)r; (void)name; (void)value; return ESP_OK;}
static int httpd_req_get_hdr_value_str(httpd_req_t *r, const char *name, char *buf, size_t len)
{
    assert(!strcmp(name,"Content-Type"));
    if(!r->content_type || strlen(r->content_type)>=len) return ESP_FAIL;
    strcpy(buf,r->content_type);
    return ESP_OK;
}
static int httpd_req_recv(httpd_req_t *r, char *buf, size_t len)
{
    size_t n=strlen(r->body);
    if(n>len) n=len;
    if(n>7) n=7;
    memcpy(buf,r->body,n);
    r->body+=n;
    return (int)n;
}
static TickType_t xTaskGetTickCount(void) { return 0; }
#define pdMS_TO_TICKS(ms) (ms)
#define portMAX_DELAY 0
#define pdPASS 1

/* Include the 606 store/submit/profile for real logic */
#define LOOM606_HOST 1
#include "model_profile_606.h"
#include "model_profile_606.inc"
#include "model_store_606.inc"
#include "model_submit_606.inc"

#include "sta_static_606.c"

int main(void)
{
    /* Setup: ready state */
    net_up=true; assoc=true; ip=0x0200000a;
    assert(loom_config_static_sta_ready(&st)==ESP_OK);
    assert(count==3); /* GET, HEAD, POST */
    assert(regs[0].method==HTTP_GET);
    assert(regs[1].method==HTTP_HEAD);
    assert(regs[2].method==HTTP_POST);

    status=200;
    /* GET returns form page */
    httpd_req_t get={.uri="/loom/config",.method=HTTP_GET,.content_len=0,.has_encoding=0};
    assert(regs[0].handler(&get)==ESP_OK);
    assert(status==200);
    assert(sent && sent_len==sizeof(loom_public_config_page));
    printf("GET form page: %zu bytes\n",sent_len);

    /* HEAD returns headers only */
    httpd_req_t head={.uri="/loom/config",.method=HTTP_HEAD,.content_len=0,.has_encoding=0};
    assert(regs[1].handler(&head)==ESP_OK);
    assert(status==200 && sent==NULL && sent_len==sizeof(loom_public_config_page));

    /* POST without content-type fails */
    httpd_req_t bad_post={.uri="/loom/config",.method=HTTP_POST,.content_len=100,.has_encoding=0,.content_type=NULL};
    assert(regs[2].handler(&bad_post)==ESP_OK);
    assert(status==400);

    /* POST with wrong content-type fails */
    httpd_req_t wrong_type={.uri="/loom/config",.method=HTTP_POST,.content_len=100,.has_encoding=0,.content_type="text/plain"};
    assert(regs[2].handler(&wrong_type)==ESP_OK);
    assert(status==400);

    const char *body="p=3&u=https%3A%2F%2Fapi.example.com%2Fv1&m=test&e=0&r=1&k=fake%2Bkey%3D";
    httpd_req_t req={.uri="/loom/config",.method=HTTP_POST,.content_type=LOOM_CONFIG_FORM_TYPE};
    #define POST(text,code) do { req.body=(text); req.content_len=strlen(req.body); status=0; \
        assert(regs[2].handler(&req)==ESP_OK && status==(code)); \
        assert(!sent || !strstr(sent,"fake")); } while(0)
    req.has_encoding=1;
    POST(body,400);
    req.has_encoding=0;
    req.body=body;
    req.content_len=strlen(body)+1;
    assert(regs[2].handler(&req)==ESP_FAIL);
    m575_profile_t p;
    assert(m575_load(&p)==M575_EMPTY);
    POST(body,200);
    assert(m575_load(&p)==M575_OK && !strcmp(p.key,"fake+key="));
    POST("p=3&u=https://api.example.com/v1&m=second&e=0&r=0&k=",200);
    POST("p=3&u=https://else.example.com/v1&m=test&e=0&r=0&k=",409);
    POST("p=3&u=https://api.example.com/v1&m=test&e=0&r=1&k=%00",422);
    POST("p=3&u=https://api.example.com/v1&m=test&e=0&r=1&k=a&k=b",422);
    assert(!atomic_flag_test_and_set(&m606_busy));
    POST("p=3&u=https://api.example.com/v1&m=test&e=0&r=0&k=",503);
    atomic_flag_clear(&m606_busy);
    assert(loom_config_static_sta_lost()==ESP_OK);
    POST(body,503);
    assert(m575_load(&p)==M575_OK && !strcmp(p.model,"second") && !strcmp(p.key,"fake+key="));
    assert(unlink(M606_FILE)==0);
    puts("PASS 606 registered GET/HEAD, fragmented POST, reopen, retain, invalid, busy, lost STA");
    return 0;
}
