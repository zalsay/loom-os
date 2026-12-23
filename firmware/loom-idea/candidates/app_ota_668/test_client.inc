/* libcurl replaces only IDF transport. Run the scheduled worker on demand. */
#include <curl/curl.h>
#define HTTP_METHOD_GET 12
#define esp_crt_bundle_attach 1
typedef struct {const char *url; int method, timeout_ms, disable_auto_redirect, crt_bundle_attach;} esp_http_client_config_t;
typedef CURL *esp_http_client_handle_t;
static void (*scheduled)(void *);
static int xTaskCreate(void (*fn)(void *),const char *name,int stack,void *arg,int pri,void *out) {
    assert(!scheduled);scheduled=fn;return pdPASS;
}
static void vTaskDelete(void *task) {assert(!task);}
static char transport[70000];
static size_t cursor,received;
static bool complete;
static size_t receive_part(char *src,size_t n,size_t m,void *ctx) {
    assert(received+n*m<=sizeof transport);
    memcpy(transport+received,src,n*m);
    received+=n*m;
    return n*m;
}
static CURL *__real_esp_http_client_init(const esp_http_client_config_t *cfg) {
    assert(cfg->method==HTTP_METHOD_GET && cfg->crt_bundle_attach && cfg->disable_auto_redirect);
    assert(strstr(cfg->url,"http://127.0.0.1:")==cfg->url);
    CURL *c=curl_easy_init();
    curl_easy_setopt(c,CURLOPT_URL,cfg->url);
    curl_easy_setopt(c,CURLOPT_NOPROXY,"*");
    curl_easy_setopt(c,CURLOPT_TIMEOUT_MS,3000L);
    curl_easy_setopt(c,CURLOPT_WRITEFUNCTION,receive_part);
    cursor=received=0;
    return c;
}
static int esp_http_client_set_header(CURL *c,const char *k,const char *v) {
    assert(!strcmp(k,"Accept-Encoding") && !strcmp(v,"identity"));return ESP_OK;
}
static int esp_http_client_open(CURL *c,int n) {
    assert(!n);
    CURLcode result=curl_easy_perform(c);
    complete=result==CURLE_OK;
    return complete || result==CURLE_PARTIAL_FILE?ESP_OK:ESP_FAIL;
}
static int64_t esp_http_client_fetch_headers(CURL *c) {
    curl_off_t n=-1;
    curl_easy_getinfo(c,CURLINFO_CONTENT_LENGTH_DOWNLOAD_T,&n);
    return n<0?0:n;
}
static int esp_http_client_get_status_code(CURL *c) {
    long http;
    curl_easy_getinfo(c,CURLINFO_RESPONSE_CODE,&http);
    return (int)http;
}
static int esp_http_client_read(CURL *c,char *out,int n) {
    if(n>311) n=311;
    if((size_t)n>received-cursor) n=(int)(received-cursor);
    memcpy(out,transport+cursor,n);cursor+=n;return n;
}
static bool esp_http_client_is_complete_data_received(CURL *c) {return complete && cursor==received;}
static void __real_esp_http_client_cleanup(CURL *c) {curl_easy_cleanup(c);}
