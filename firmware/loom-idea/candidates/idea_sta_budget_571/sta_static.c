/*
 * Dormant component for a future IDEA target with an existing STA owner.
 * Only that owner calls these lifecycle functions, serially. This unit never
 * initiates Wi-Fi, changes its configuration, serves mutable data, or saves it.
 */
#include <stdbool.h>
#include <stdatomic.h>
#include <string.h>

#include "esp_http_server.h"
#include "esp_netif.h"
#include "esp_wifi.h"
#include "lwip/sockets.h"

#include "public_config_page_571.h"

static const char route[] = "/loom/config";
static struct ifreq bound_interface;
static httpd_handle_t listener;
static _Atomic bool ready;
static uint32_t live_addr;

static esp_err_t serve(httpd_req_t *req)
{
    if (!atomic_load_explicit(&ready, memory_order_acquire)) {
        esp_err_t err = httpd_resp_set_status(req, "503 Service Unavailable");
        return err == ESP_OK ? httpd_resp_send(req, NULL, 0) : err;
    }
    if (strcmp(req->uri, route) != 0 ||
        (req->method != HTTP_GET && req->method != HTTP_HEAD)) {
        return httpd_resp_send_err(req, HTTPD_404_NOT_FOUND, NULL);
    }
    if (req->content_len || httpd_req_get_hdr_value_len(req, "Transfer-Encoding")) {
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, NULL);
    }
    esp_err_t err = httpd_resp_set_type(req, "text/html; charset=utf-8");
    if (err != ESP_OK) return err;
#ifdef LOOM_CFG_PUBLIC_GZIP
    err = httpd_resp_set_hdr(req, "Content-Encoding", "gzip");
    if (err != ESP_OK) return err;
#endif
    /* Reviewed S31 SDK emits Content-Length from len, but writes no body
     * when the buffer is NULL. HEAD therefore describes the GET resource. */
    return httpd_resp_send(req, req->method == HTTP_HEAD ? NULL : (const char *)loom_public_config_page,
                          (ssize_t)sizeof(loom_public_config_page));
}

esp_err_t loom_config_static_sta_lost(void)
{
    atomic_store_explicit(&ready, false, memory_order_release);
    if (!listener) return ESP_OK;
    esp_err_t err = httpd_stop(listener);
    if (err == ESP_OK) {
        listener = NULL;
        live_addr = 0;
    }
    return err;
}

esp_err_t loom_config_static_sta_ready(esp_netif_t *sta)
{
    esp_netif_ip_info_t lease = {0};
    wifi_ap_record_t connection = {0};
    if (!sta || sta != esp_netif_get_handle_from_ifkey("WIFI_STA_DEF") ||
        !esp_netif_is_netif_up(sta) || esp_wifi_sta_get_ap_info(&connection) != ESP_OK ||
        esp_netif_get_ip_info(sta, &lease) != ESP_OK || !lease.ip.addr) {
        esp_err_t stop = loom_config_static_sta_lost();
        return stop == ESP_OK ? ESP_ERR_INVALID_STATE : stop;
    }
    if (listener && live_addr == lease.ip.addr && atomic_load_explicit(&ready, memory_order_acquire)) return ESP_OK;
    esp_err_t err = loom_config_static_sta_lost();
    if (err != ESP_OK) return err;

    memset(&bound_interface, 0, sizeof(bound_interface));
    err = esp_netif_get_netif_impl_name(sta, bound_interface.ifr_name);
    if (err != ESP_OK || !bound_interface.ifr_name[0]) return ESP_ERR_INVALID_STATE;

    httpd_config_t opts = HTTPD_DEFAULT_CONFIG();
    opts.if_name = &bound_interface;  /* No fallback to all interfaces. */
    opts.max_uri_handlers = 2;
    opts.max_open_sockets = 3;
    opts.backlog_conn = 2;
    opts.recv_wait_timeout = 2;
    opts.send_wait_timeout = 2;
    opts.keep_alive_enable = false;
    opts.uri_match_fn = NULL;         /* No wildcard matcher. */
    err = httpd_start(&listener, &opts);
    if (err != ESP_OK) {
        listener = NULL;
        return err;
    }
    const httpd_uri_t get = {.uri = route, .method = HTTP_GET, .handler = serve};
    const httpd_uri_t head = {.uri = route, .method = HTTP_HEAD, .handler = serve};
    err = httpd_register_uri_handler(listener, &get);
    if (err == ESP_OK) err = httpd_register_uri_handler(listener, &head);
    if (err != ESP_OK) {
        esp_err_t stop = loom_config_static_sta_lost();
        return stop == ESP_OK ? err : stop;
    }
    live_addr = lease.ip.addr;
    atomic_store_explicit(&ready, true, memory_order_release);
    return ESP_OK;
}
