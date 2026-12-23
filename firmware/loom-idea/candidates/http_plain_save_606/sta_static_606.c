/* HTTP plain-text config page + POST save for /loom/config.
 * Extends sta_static.c pattern: GET serves form HTML (gzip), POST parses
 * urlencoded form and commits via l606_model_submit. No HTTPS, no auth,
 * no Origin checks. Bound to WIFI_STA_DEF only. */
#include <stdbool.h>
#include <stdio.h>
#include <stdatomic.h>
#include <string.h>
#include <stdlib.h>

#ifndef LOOM606_HOST
#include "esp_http_server.h"
#include "esp_netif.h"
#include "esp_wifi.h"
#include "lwip/sockets.h"
#endif

#include "model_profile_606.h"
#ifdef LOOM606_HOST
#include "public_config_page_606.h"
#else
#include "public_config_page_571.h"
#endif

static const char route[] = "/loom/config";
static struct ifreq bound_interface;
static httpd_handle_t listener;
static _Atomic bool ready;
static uint32_t live_addr;

static esp_err_t serve_get(httpd_req_t *req)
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
    err = httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    if (err != ESP_OK) return err;
    return httpd_resp_send(req, req->method == HTTP_HEAD ? NULL : (const char *)loom_public_config_page,
                          (ssize_t)sizeof(loom_public_config_page));
}

static esp_err_t serve_post(httpd_req_t *req)
{
    if (!atomic_load_explicit(&ready, memory_order_acquire)) {
        esp_err_t err = httpd_resp_set_status(req, "503 Service Unavailable");
        return err == ESP_OK ? httpd_resp_send(req, NULL, 0) : err;
    }
    if (strcmp(req->uri, route) != 0 || req->method != HTTP_POST) {
        return httpd_resp_send_err(req, HTTPD_404_NOT_FOUND, NULL);
    }
    char type[sizeof LOOM_CONFIG_FORM_TYPE];
    if (httpd_req_get_hdr_value_str(req, "Content-Type", type, sizeof type) != ESP_OK ||
        strcmp(type, LOOM_CONFIG_FORM_TYPE) != 0) {
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, NULL);
    }
    if (httpd_req_get_hdr_value_len(req, "Transfer-Encoding")) {
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, NULL);
    }
    const size_t n = req->content_len;
    if (!n || n > LOOM_CONFIG_FORM_MAX) {
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, NULL);
    }
    char *body = malloc(n);
    if (!body) {
        esp_err_t err = httpd_resp_set_status(req, "503 Service Unavailable");
        return err == ESP_OK ? httpd_resp_send(req, NULL, 0) : err;
    }
    size_t left = n;
    const TickType_t start = xTaskGetTickCount();
    while (left && (TickType_t)(xTaskGetTickCount() - start) < pdMS_TO_TICKS(2500)) {
        const int got = httpd_req_recv(req, body + (n - left), left);
        if (got <= 0 || (size_t)got > left) break;
        left -= (size_t)got;
    }
    int result = L606_INVALID;
    if (!left && atomic_load(&ready) && (TickType_t)(xTaskGetTickCount() - start) < pdMS_TO_TICKS(2500))
        result = loom_form_submit(body, n);
    m575_wipe(body, n);
    free(body);
    if (left) return ESP_FAIL;

    const char *status;
    const char *msg;
    switch (result) {
    case L606_SAVED:
        status = "200 OK"; msg = "Saved."; break;
    case L606_UNCHANGED:
        status = "200 OK"; msg = "Settings unchanged."; break;
    case L606_KEY_REQUIRED:
        status = "409 Conflict"; msg = "Enter the API key for this provider and address."; break;
    case L606_STORAGE_UNAVAILABLE:
        status = "503 Service Unavailable"; msg = "Storage busy."; break;
    case L606_WRITE_FAILED:
    case L606_READ_FAILED:
        status = "500 Internal Server Error"; msg = "Could not save model settings."; break;
    default:
        status = "422 Unprocessable Content"; msg = "Check model settings."; break;
    }
    esp_err_t err = httpd_resp_set_status(req, status);
    if (err != ESP_OK) return err;
    err = httpd_resp_set_type(req, "text/html; charset=utf-8");
    if (err != ESP_OK) return err;
    char reply[144];
    int bytes = snprintf(reply, sizeof reply, "%s <a href=\"/loom/config\">Back to AI Model</a>", msg);
    if (bytes < 0 || (size_t)bytes >= sizeof reply) return ESP_FAIL;
    return httpd_resp_send(req, reply, bytes);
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
    opts.stack_size = 8192;
    opts.if_name = &bound_interface;
    opts.max_uri_handlers = 4;
    opts.max_open_sockets = 4;
    opts.backlog_conn = 2;
    opts.recv_wait_timeout = 2;
    opts.send_wait_timeout = 2;
    opts.keep_alive_enable = false;
    opts.uri_match_fn = NULL;
    err = httpd_start(&listener, &opts);
    if (err != ESP_OK) {
        listener = NULL;
        return err;
    }
    const httpd_uri_t get = {.uri = route, .method = HTTP_GET, .handler = serve_get};
    const httpd_uri_t head = {.uri = route, .method = HTTP_HEAD, .handler = serve_get};
    const httpd_uri_t post = {.uri = route, .method = HTTP_POST, .handler = serve_post};
    err = httpd_register_uri_handler(listener, &get);
    if (err == ESP_OK) err = httpd_register_uri_handler(listener, &head);
    if (err == ESP_OK) err = httpd_register_uri_handler(listener, &post);
    if (err != ESP_OK) {
        esp_err_t stop = loom_config_static_sta_lost();
        return stop == ESP_OK ? err : stop;
    }
    live_addr = lease.ip.addr;
    atomic_store_explicit(&ready, true, memory_order_release);
    return ESP_OK;
}
