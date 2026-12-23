/* Borrow the APP slot, never the system ASR slot or the physical codec. */
#include "audio_hub.h"

static loom_voice_state loom_voice_capture(uint8_t *pcm, size_t *length)
{
    *length = 0;
    audio_capture_handle_t hub = NULL;
    audio_capture_sub_handle_t sub = NULL;
    const audio_capture_sub_format_t format = {
        .sample_rate = LV_VOICE_RATE, .channels = 1, .bits = 16,
    };
    if (atomic_load(&loom_voice_cancel) || audio_hub_get_capture(&hub) != ESP_OK || !hub)
        return VOICE_MIC;
    if (audio_capture_open_subscriber(hub, AUDIO_CAPTURE_SUB_APP, &format, "loom/voice", &sub) != ESP_OK)
        return VOICE_MIC;

    loom_voice_state result = VOICE_MIC;
    uint32_t rate = 0;
    uint8_t channels = 0, bits = 0;
    bool ok = audio_capture_sub_info(sub, &rate, &channels, &bits) == ESP_OK
              && rate == LV_VOICE_RATE && channels == 1 && bits == 16
              && audio_capture_sub_flush(sub) == ESP_OK;
    if (ok && !atomic_load(&loom_voice_cancel)) {
        size_t captured = 0;
        int64_t last_frame = esp_timer_get_time();
        const int64_t deadline = last_frame + 8000000;
        atomic_store(&loom_voice_phase, VOICE_RECORDING);
        while (captured < LV_VOICE_PCM_LIMIT && esp_timer_get_time() < deadline &&
               !atomic_load(&loom_voice_stop) && !atomic_load(&loom_voice_cancel)) {
            size_t chunk = LV_VOICE_PCM_LIMIT - captured;
            if (chunk > 640) chunk = 640;
            size_t got = audio_capture_sub_read(sub, pcm + captured, chunk, 40);
            if (got > chunk || (got & 1U)) { ok = false; break; }
            const int64_t now = esp_timer_get_time();
            if (got) {
                captured += got;
                last_frame = now;
            } else if (now - last_frame >= 400000) {
                ok = false;
                break;
            }
        }
        if (ok && !atomic_load(&loom_voice_cancel)) {
            uint64_t dropped = 0;
            if (audio_capture_sub_get_dropped_bytes(sub, &dropped) == ESP_OK && dropped == 0) {
                *length = captured;
                result = captured ? VOICE_SENDING : VOICE_EMPTY;
            }
        }
    }
    if (audio_capture_close_subscriber(sub) != ESP_OK) {
        *length = 0;
        result = VOICE_MIC;
    }
    return result;
}
