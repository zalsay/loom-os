/* SYSTEM-only binding. Audio, TLS and Wi-Fi never run on the LVGL task. */
#include "voice_wire.h"
#include <stdatomic.h>
#include <stdio.h>
#include <strings.h>
#include <time.h>
#include "bsp/esp_mosaico.h"
#include "esp_codec_dev.h"
#include "esp_crt_bundle.h"
#include "esp_event.h"
#include "esp_heap_caps.h"
#include "esp_http_client.h"
#include "esp_netif.h"
#include "esp_netif_sntp.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "nvs.h"
#include "nvs_flash.h"

typedef enum {
    VOICE_IDLE, VOICE_PREPARING, VOICE_RECORDING, VOICE_SENDING,
    VOICE_SENT, VOICE_FAILED, VOICE_SETUP, VOICE_MIC, VOICE_EMPTY,
    VOICE_NETWORK, VOICE_REFUSED, VOICE_CONTINUATION
} loom_voice_state;
static atomic_int loom_voice_phase;
static atomic_bool loom_voice_stop, loom_voice_cancel;
static const char *const loom_voice_states[] = {
    "idle", "preparing", "recording", "sending", "sent", "failed", "setup",
    "microphone", "empty", "network", "refused", "continuation",
};

typedef struct {
    char auth[2056]; /* "Bearer " plus bounded NUL-terminated token */
    wifi_config_t sta;
} loom_voice_config;

static void loom_voice_wipe(void *p, size_t n)
{
    volatile uint8_t *out = p;
    while (n--) *out++ = 0;
}

static bool loom_voice_configure(loom_voice_config *cfg)
{
    nvs_handle_t nvs;
    /* Do not erase a partition or log the contents on initialization failure. */
    if (nvs_flash_init() != ESP_OK || nvs_open("loom_voice", NVS_READONLY, &nvs) != ESP_OK) return false;
    size_t len = sizeof(cfg->auth) - 7, ssid = sizeof(cfg->sta.sta.ssid), pass = sizeof(cfg->sta.sta.password);
    memcpy(cfg->auth, "Bearer ", 7);
    bool ok = nvs_get_str(nvs, "mr_token", cfg->auth + 7, &len) == ESP_OK && len > 1
        && nvs_get_str(nvs, "wifi_ssid", (char *)cfg->sta.sta.ssid, &ssid) == ESP_OK && ssid > 1
        && nvs_get_str(nvs, "wifi_pass", (char *)cfg->sta.sta.password, &pass) == ESP_OK
        && (pass == 1 || pass >= 9);
    nvs_close(nvs);
    if (!ok) return false;
    for (size_t i = 7; i < 7 + len - 1; ++i) {
        const char c = cfg->auth[i];
        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z')
              || c == '-' || c == '_' || c == '.')) return false;
    }
    cfg->sta.sta.threshold.authmode = pass > 1 ? WIFI_AUTH_WPA2_PSK : WIFI_AUTH_OPEN;
    return true;
}

typedef struct {
    esp_netif_t *sta;
    bool wifi_owned;
    bool started;
} loom_voice_net;

static bool loom_voice_has_ip(esp_netif_t *sta)
{
    esp_netif_ip_info_t ip;
    return sta && esp_netif_is_netif_up(sta) && esp_netif_get_ip_info(sta, &ip) == ESP_OK && ip.ip.addr;
}

static bool loom_voice_wifi(loom_voice_net *net, wifi_config_t *cfg)
{
    esp_err_t err = esp_netif_init();
    if (err != ESP_OK && err != ESP_ERR_INVALID_STATE) return false;
    err = esp_event_loop_create_default();
    if (err != ESP_OK && err != ESP_ERR_INVALID_STATE) return false;
    /* If someone already owns STA, never reconfigure, disconnect or deinit it. */
    esp_netif_t *existing = esp_netif_get_handle_from_ifkey("WIFI_STA_DEF");
    if (existing) return loom_voice_has_ip(existing);
    wifi_mode_t mode;
    if (esp_wifi_get_mode(&mode) != ESP_ERR_WIFI_NOT_INIT) return false;
    wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    init.nvs_enable = 0;
    if (esp_wifi_init(&init) != ESP_OK) return false;
    net->wifi_owned = true;
    const esp_netif_config_t if_cfg = ESP_NETIF_DEFAULT_WIFI_STA();
    net->sta = esp_netif_new(&if_cfg);
    if (!net->sta || esp_netif_attach_wifi_station(net->sta) != ESP_OK
        || esp_wifi_set_default_wifi_sta_handlers() != ESP_OK
        || esp_wifi_set_storage(WIFI_STORAGE_RAM) != ESP_OK
        || esp_wifi_set_mode(WIFI_MODE_STA) != ESP_OK
        || esp_wifi_set_config(WIFI_IF_STA, cfg) != ESP_OK
        || esp_wifi_start() != ESP_OK) return false;
    net->started = true;
    if (esp_wifi_connect() != ESP_OK) return false;
    const int64_t deadline = esp_timer_get_time() + 12000000;
    while (!atomic_load(&loom_voice_cancel) && esp_timer_get_time() < deadline) {
        if (loom_voice_has_ip(net->sta)) return true;
        vTaskDelay(pdMS_TO_TICKS(100));
    }
    return false;
}

static void loom_voice_wifi_close(loom_voice_net *net)
{
    if (net->started) esp_wifi_stop();
    if (net->sta) esp_netif_destroy_default_wifi(net->sta);
    if (net->wifi_owned) esp_wifi_deinit();
}

static bool loom_voice_clock(void)
{
    if (time(NULL) >= 1735689600) return true; /* TLS still verifies real certificate dates. */
    esp_sntp_config_t cfg = ESP_NETIF_SNTP_DEFAULT_CONFIG("time.cloudflare.com");
    if (esp_netif_sntp_init(&cfg) != ESP_OK) return false;
    const int64_t end = esp_timer_get_time() + 8000000;
    while (!atomic_load(&loom_voice_cancel) && esp_timer_get_time() < end && time(NULL) < 1735689600)
        vTaskDelay(pdMS_TO_TICKS(100));
    esp_netif_sntp_deinit();
    return time(NULL) >= 1735689600;
}

static void loom_voice_uuid(char *uuid)
{
    uint8_t random[16];
    static const char hex[] = "0123456789abcdef";
    esp_fill_random(random, sizeof(random));
    random[6] = (random[6] & 15) | 64;
    random[8] = (random[8] & 63) | 128;
    for (unsigned i = 0; i < 16; ++i) {
        if (i == 4 || i == 6 || i == 8 || i == 10) *uuid++ = '-';
        *uuid++ = hex[random[i] >> 4];
        *uuid++ = hex[random[i] & 15];
    }
    *uuid = 0;
}

typedef struct {
    esp_http_client_handle_t http;
    int64_t deadline;
    bool content_type;
    bool type_seen;
    bool forbidden_header;
} loom_voice_http;

static esp_err_t loom_voice_header(esp_http_client_event_t *event)
{
    if (event->event_id != HTTP_EVENT_ON_HEADER) return ESP_OK;
    loom_voice_http *ctx = event->user_data;
    if (!strcasecmp(event->header_key, "Content-Type")) {
        ctx->forbidden_header |= ctx->type_seen;
        ctx->type_seen = true;
        ctx->content_type = !strcasecmp(event->header_value, "application/octet-stream");
    } else if (!strcasecmp(event->header_key, "Content-Encoding")
               || !strcasecmp(event->header_key, "Transfer-Encoding")) ctx->forbidden_header = true;
    return ESP_OK;
}

static bool loom_voice_io_ok(const loom_voice_http *ctx)
{
    return !atomic_load(&loom_voice_cancel) && esp_timer_get_time() < ctx->deadline;
}

static bool loom_voice_write_http(void *arg, const void *data, size_t len)
{
    loom_voice_http *ctx = arg;
    const char *bytes = data;
    while (len && loom_voice_io_ok(ctx)) {
        int sent = esp_http_client_write(ctx->http, bytes, len);
        if (sent <= 0 || (size_t)sent > len) return false;
        len -= sent;
        bytes += sent;
    }
    return len == 0;
}

static bool loom_voice_read(loom_voice_http *ctx, uint8_t *out, size_t len)
{
    while (len && loom_voice_io_ok(ctx)) {
        int got = esp_http_client_read(ctx->http, (char *)out, len);
        if (got <= 0 || (size_t)got > len) return false;
        len -= got;
        out += got;
    }
    return len == 0;
}

static loom_voice_state loom_voice_receive(loom_voice_http *ctx)
{
    /* Read headers in short intervals: fusion inference can take up to 240 s. */
    int64_t length;
    do {
        length = esp_http_client_fetch_headers(ctx->http);
    } while (length == -ESP_ERR_HTTP_EAGAIN && loom_voice_io_ok(ctx));
    const int status = esp_http_client_get_status_code(ctx->http);
    if (length < 0) return VOICE_FAILED;
    if (status != 200) return status > 0 ? VOICE_REFUSED : VOICE_FAILED;
    if (!ctx->content_type || ctx->forbidden_header || esp_http_client_is_chunked_response(ctx->http)
        || length < LV_VOICE_DR_HEADER || length > LV_VOICE_DR_HEADER + 16384 + 512 + 1152000)
        return VOICE_FAILED;
    uint8_t buffer[1024];
    size_t token_at;
    if (!loom_voice_read(ctx, buffer, LV_VOICE_DR_HEADER)
        || !lv_voice_response(buffer, (size_t)length, &token_at)) return VOICE_FAILED;
    bool ok = true;
    for (size_t pos = LV_VOICE_DR_HEADER; pos < (size_t)length && ok;) {
        size_t count = (size_t)length - pos;
        if (count > sizeof(buffer)) count = sizeof(buffer);
        if (!loom_voice_read(ctx, buffer, count)) { ok = false; break; }
        for (size_t i = 0; token_at && i < count; ++i) {
            const uint8_t ch = buffer[i];
            if (pos + i >= token_at && !((ch >= '0' && ch <= '9') || (ch >= 'a' && ch <= 'f'))) ok = false;
        }
        pos += count;
    }
    loom_voice_wipe(buffer, sizeof(buffer));
    if (!ok || !esp_http_client_is_complete_data_received(ctx->http)) return VOICE_FAILED;
    return token_at ? VOICE_CONTINUATION : VOICE_SENT;
}

static loom_voice_state loom_voice_submit(loom_voice_config *cfg, uint8_t *wav, size_t pcm)
{
    loom_voice_net net = {0};
    loom_voice_http ctx = {0};
    loom_voice_state result = VOICE_NETWORK;
    if (!loom_voice_wifi(&net, &cfg->sta) || !loom_voice_clock() || atomic_load(&loom_voice_cancel))
        goto done;
    esp_http_client_config_t http_cfg = {
        .url = "https://pie.meetlife.com.cn/model-request/v1/responses",
        .method = HTTP_METHOD_POST, .disable_auto_redirect = true,
        .max_authorization_retries = -1, .crt_bundle_attach = esp_crt_bundle_attach,
        .timeout_ms = 5000, .event_handler = loom_voice_header, .user_data = &ctx,
    };
    ctx.http = esp_http_client_init(&http_cfg);
    if (!ctx.http) goto done;
    char uuid[37];
    loom_voice_uuid(uuid);
    const size_t length = lv_voice_body_length(pcm);
    ctx.deadline = esp_timer_get_time() + 25000000;
    if (esp_http_client_set_header(ctx.http, "Content-Type", "application/json") != ESP_OK
        || esp_http_client_set_header(ctx.http, "Accept", "application/octet-stream") != ESP_OK
        || esp_http_client_set_header(ctx.http, "Accept-Encoding", "identity") != ESP_OK
        || esp_http_client_set_header(ctx.http, "Authorization", cfg->auth) != ESP_OK
        || esp_http_client_set_header(ctx.http, "Idempotency-Key", uuid) != ESP_OK
        || !length || !loom_voice_io_ok(&ctx)
        || esp_http_client_open(ctx.http, length) != ESP_OK) goto done;
    result = VOICE_FAILED;
    if (lv_voice_write_body(loom_voice_write_http, &ctx, wav, pcm)) {
        loom_voice_wipe(wav, pcm + LV_VOICE_WAV_HEADER);
        ctx.deadline = esp_timer_get_time() + 250000000;
        result = loom_voice_receive(&ctx);
    }
done:
    if (ctx.http) esp_http_client_cleanup(ctx.http);
    loom_voice_wifi_close(&net);
    return result;
}

static void loom_voice_worker(void *unused)
{
    (void)unused;
    loom_voice_config cfg = {0};
    uint8_t *wav = NULL;
    loom_voice_state result = VOICE_SETUP;
    if (!loom_voice_configure(&cfg) || atomic_load(&loom_voice_cancel)) goto done;
    result = VOICE_FAILED;
    wav = heap_caps_malloc(LV_VOICE_WAV_HEADER + LV_VOICE_PCM_LIMIT, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!wav || atomic_load(&loom_voice_cancel)) goto done;
    result = VOICE_MIC;
    esp_codec_dev_handle_t mic = bsp_audio_codec_microphone_init();
    esp_codec_dev_sample_info_t fmt = {
        .bits_per_sample = 16, .channel = 1, .channel_mask = 1, .sample_rate = LV_VOICE_RATE,
    };
    if (!mic || atomic_load(&loom_voice_cancel) || esp_codec_dev_open(mic, &fmt) != ESP_CODEC_DEV_OK) goto done;
    bool capture_ok = esp_codec_dev_set_in_gain(mic, 24.0f) == ESP_CODEC_DEV_OK;
    size_t size = 0;
    const int64_t until = esp_timer_get_time() + 8000000;
    if (capture_ok) atomic_store(&loom_voice_phase, VOICE_RECORDING);
    /* 20 ms at 16 kHz mono PCM16. Use internal DMA-compatible read staging. */
    int16_t samples[320];
    while (capture_ok && size < LV_VOICE_PCM_LIMIT && esp_timer_get_time() < until
           && !atomic_load(&loom_voice_stop) && !atomic_load(&loom_voice_cancel)) {
        memset(samples, 0, sizeof(samples));
        capture_ok = esp_codec_dev_read(mic, samples, sizeof(samples)) == ESP_CODEC_DEV_OK;
        if (capture_ok) {
            memcpy(wav + LV_VOICE_WAV_HEADER + size, samples, sizeof(samples));
            size += sizeof(samples);
        }
    }
    loom_voice_wipe(samples, sizeof(samples));
    capture_ok = esp_codec_dev_close(mic) == ESP_CODEC_DEV_OK && capture_ok;
    if (!capture_ok || atomic_load(&loom_voice_cancel)) goto done;
    result = VOICE_EMPTY;
    if (size) {
        atomic_store(&loom_voice_phase, VOICE_SENDING);
        result = loom_voice_submit(&cfg, wav, size);
    }
done:
    if (wav) {
        loom_voice_wipe(wav, LV_VOICE_WAV_HEADER + LV_VOICE_PCM_LIMIT);
        heap_caps_free(wav);
    }
    loom_voice_wipe(&cfg, sizeof(cfg));
    atomic_store(&loom_voice_phase, atomic_load(&loom_voice_cancel) ? VOICE_IDLE : result);
    vTaskDelete(NULL);
}

static int loom_voice_lua_start(lua_State *vm)
{
    int phase = atomic_load(&loom_voice_phase);
    if (phase == VOICE_PREPARING || phase == VOICE_RECORDING || phase == VOICE_SENDING) {
        lua_pushboolean(vm, 0);
        lua_pushliteral(vm, "busy");
        return 2;
    }
    atomic_store(&loom_voice_stop, false);
    atomic_store(&loom_voice_cancel, false);
    atomic_store(&loom_voice_phase, VOICE_PREPARING);
    if (xTaskCreate(loom_voice_worker, "loom_voice", 8192, NULL, 4, NULL) != pdPASS) {
        atomic_store(&loom_voice_phase, VOICE_FAILED);
        lua_pushboolean(vm, 0);
    } else lua_pushboolean(vm, 1);
    return 1;
}

static int loom_voice_lua_status(lua_State *vm)
{
    lua_pushstring(vm, loom_voice_states[atomic_load(&loom_voice_phase)]);
    return 1;
}

static int loom_voice_lua_finish(lua_State *vm)
{
    if (atomic_load(&loom_voice_phase) == VOICE_RECORDING) atomic_store(&loom_voice_stop, true);
    return 0;
}

static int loom_voice_lua_cancel(lua_State *vm)
{
    (void)vm;
    atomic_store(&loom_voice_cancel, true);
    return 0;
}

static void loom_voice_bind(lua_State *vm)
{
    static const luaL_Reg methods[] = {
        {"start", loom_voice_lua_start}, {"status", loom_voice_lua_status},
        {"finish", loom_voice_lua_finish}, {"cancel", loom_voice_lua_cancel}, {NULL, NULL},
    };
    luaL_newlib(vm, methods);
    lua_setfield(vm, -2, "idea_voice");
}
