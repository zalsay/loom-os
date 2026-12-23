#include <assert.h>
#include <stdbool.h>
#include <stdatomic.h>
#include <stdint.h>
#include <string.h>

#include "audio_hub.h"

enum { LV_VOICE_RATE = 16000, LV_VOICE_PCM_LIMIT = LV_VOICE_RATE * 2 * 8 };
typedef enum { VOICE_MIC, VOICE_RECORDING, VOICE_SENDING, VOICE_EMPTY } loom_voice_state;
static atomic_bool loom_voice_stop, loom_voice_cancel;
static atomic_int loom_voice_phase;

enum { NORMAL, EARLY, CANCEL, BUSY, STALL, DROPPED, FORMAT, CLOSE_FAIL, ODD };
static int scenario, reads, opens, closes;
static int64_t clock_us;
static uint8_t pcm[LV_VOICE_PCM_LIMIT];
struct audio_capture_t { int unused; };
struct audio_capture_subscriber { int unused; };
static struct audio_capture_t capture;
static struct audio_capture_subscriber subscriber;

static int64_t esp_timer_get_time(void) { return clock_us; }
#include "capture.inc"

esp_err_t audio_hub_get_capture(audio_capture_handle_t *out)
{
    *out = &capture;
    return ESP_OK;
}

esp_err_t audio_capture_open_subscriber(audio_capture_handle_t hub, audio_capture_subscriber_role_t role,
                                       const audio_capture_sub_format_t *format, const char *tag,
                                       audio_capture_sub_handle_t *out)
{
    assert(hub == &capture && role == AUDIO_CAPTURE_SUB_APP && strcmp(tag, "loom/voice") == 0);
    assert(format->sample_rate == 16000 && format->channels == 1 && format->bits == 16);
    ++opens;
    if (scenario == BUSY) return ESP_ERR_INVALID_STATE;
    *out = &subscriber;
    return ESP_OK;
}

esp_err_t audio_capture_sub_info(audio_capture_sub_handle_t sub, uint32_t *rate, uint8_t *ch, uint8_t *bits)
{
    assert(sub == &subscriber);
    *rate = scenario == FORMAT ? 48000 : 16000;
    *ch = 1;
    *bits = 16;
    return ESP_OK;
}

esp_err_t audio_capture_sub_flush(audio_capture_sub_handle_t sub)
{
    assert(sub == &subscriber && reads == 0);
    return ESP_OK;
}

size_t audio_capture_sub_read(audio_capture_sub_handle_t sub, void *buf, size_t bytes, uint32_t timeout_ms)
{
    assert(sub == &subscriber && timeout_ms == 40 && bytes <= 640);
    assert(atomic_load(&loom_voice_phase) == VOICE_RECORDING);
    ++reads;
    if (scenario == STALL) { clock_us += 40000; return 0; }
    if (scenario == ODD) return 1;
    clock_us += 20000;
    memset(buf, 42, bytes);
    if (reads == 3) {
        if (scenario == EARLY) atomic_store(&loom_voice_stop, true);
        if (scenario == CANCEL) atomic_store(&loom_voice_cancel, true);
    }
    return bytes;
}

esp_err_t audio_capture_sub_get_dropped_bytes(audio_capture_sub_handle_t sub, uint64_t *dropped)
{
    assert(sub == &subscriber);
    *dropped = scenario == DROPPED ? 640 : 0;
    return ESP_OK;
}

esp_err_t audio_capture_close_subscriber(audio_capture_sub_handle_t sub)
{
    assert(sub == &subscriber);
    ++closes;
    return scenario == CLOSE_FAIL ? ESP_FAIL : ESP_OK;
}

int main(void)
{
    const struct {
        int kind;
        loom_voice_state result;
        size_t length;
        int expected_reads;
    } tests[] = {
        {NORMAL, VOICE_SENDING, LV_VOICE_PCM_LIMIT, 400},
        {EARLY, VOICE_SENDING, 1920, 3},
        {CANCEL, VOICE_MIC, 0, 3},
        {BUSY, VOICE_MIC, 0, 0},
        {STALL, VOICE_MIC, 0, 10},
        {DROPPED, VOICE_MIC, 0, 400},
        {FORMAT, VOICE_MIC, 0, 0},
        {CLOSE_FAIL, VOICE_MIC, 0, 400},
        {ODD, VOICE_MIC, 0, 1},
    };
    for (size_t i = 0; i < sizeof(tests) / sizeof(tests[0]); ++i) {
        scenario = tests[i].kind;
        reads = opens = closes = 0;
        clock_us = 0;
        atomic_store(&loom_voice_stop, false);
        atomic_store(&loom_voice_cancel, false);
        atomic_store(&loom_voice_phase, VOICE_MIC);
        size_t length = 33;
        assert(loom_voice_capture(pcm, &length) == tests[i].result);
        assert(length == tests[i].length && reads == tests[i].expected_reads);
        assert(opens == 1 && closes == (scenario == BUSY ? 0 : 1));
        for (size_t j = 0; j < length; ++j) assert(pcm[j] == 42);
    }
    puts("PASS 9 shared-capture cases: limit, send, cancel, busy, stall, drop, format, close, frame alignment");
}
