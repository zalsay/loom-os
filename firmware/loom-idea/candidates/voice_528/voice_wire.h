#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

enum { LV_VOICE_RATE = 16000, LV_VOICE_PCM_LIMIT = LV_VOICE_RATE * 2 * 8,
       LV_VOICE_WAV_HEADER = 44, LV_VOICE_DR_HEADER = 20 };

/* ESP-Claw context is part of the standard Responses instructions, not an
 * additional field or a second request. No project data or secrets in it. */
static const char lv_voice_json_prefix[] =
    "{\"audio_model\":\"pad\","
    "\"instructions\":\"You are ESP-Claw on the Loom OS Mosaico launcher. "
    "Reply briefly in the user's language. Do not call tools or change device state.\","
    "\"input\":[],\"tools\":[{\"type\":\"function\",\"name\":\"device_status\","
    "\"description\":\"Read current device status without changing it.\","
    "\"parameters\":{\"type\":\"object\",\"properties\":{},\"additionalProperties\":false}}],"
    "\"stream\":false,\"store\":false,\"max_output_tokens\":384,"
    "\"parallel_tool_calls\":false,\"include\":[\"reasoning.encrypted_content\"],\"audio\":\"";

typedef bool (*lv_voice_write)(void *, const void *, size_t);

static void lv_voice_le32(uint8_t *p, uint32_t n)
{
    for (unsigned i = 0; i < 4; ++i) p[i] = (uint8_t)(n >> (8 * i));
}

static uint32_t lv_voice_be32(const uint8_t *p)
{
    return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 8) | p[3];
}

static size_t lv_voice_body_length(size_t pcm)
{
    if (!pcm || pcm > LV_VOICE_PCM_LIMIT || pcm % 2) return 0;
    return sizeof(lv_voice_json_prefix) - 1 + ((LV_VOICE_WAV_HEADER + pcm + 2) / 3) * 4 + 2;
}

/* 'wav' has 44 reserved bytes ahead of the little-endian PCM already in RAM.
 * Encode in independent multiple-of-three chunks, padding only the last one. */
static bool lv_voice_write_body(lv_voice_write write, void *ctx, uint8_t *wav, size_t pcm)
{
    static const uint8_t header[LV_VOICE_WAV_HEADER] = {
        'R','I','F','F',0,0,0,0,'W','A','V','E','f','m','t',' ',16,0,0,0,
        1,0,1,0,0x80,0x3e,0,0,0,0x7d,0,0,2,0,16,0,'d','a','t','a',0,0,0,0,
    };
    static const char b64[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    if (!lv_voice_body_length(pcm)) return false;
    memcpy(wav, header, sizeof(header));
    lv_voice_le32(wav + 4, pcm + 36);
    lv_voice_le32(wav + 40, pcm);
    if (!write(ctx, lv_voice_json_prefix, sizeof(lv_voice_json_prefix) - 1)) return false;
    char output[1024];
    size_t left = pcm + LV_VOICE_WAV_HEADER;
    bool ok = true;
    while (left && ok) {
        size_t used = 0;
        while (left && used < sizeof(output)) {
            unsigned a = wav[0], b = left > 1 ? wav[1] : 0, c = left > 2 ? wav[2] : 0;
            output[used++] = b64[a >> 2];
            output[used++] = b64[((a & 3) << 4) | (b >> 4)];
            output[used++] = left > 1 ? b64[((b & 15) << 2) | (c >> 6)] : '=';
            output[used++] = left > 2 ? b64[c & 63] : '=';
            size_t count = left >= 3 ? 3 : left;
            left -= count;
            wav += count;
        }
        ok = write(ctx, output, used);
    }
    volatile char *erase = output;
    for (size_t i = 0; i < sizeof(output); ++i) erase[i] = 0;
    return ok && write(ctx, "\"}", 2);
}

/* First turn only: check lengths in the protocol order before summing. */
static bool lv_voice_response(const uint8_t *header, size_t length, size_t *token_at)
{
    if (memcmp(header, "DR01", 4)) return false;
    uint32_t model = lv_voice_be32(header + 4), transcript = lv_voice_be32(header + 8);
    uint32_t token = lv_voice_be32(header + 12), pcm = lv_voice_be32(header + 16);
    if (!model || model > 16384 || !transcript || transcript > 512) return false;
    if (token ? (token != 64 || pcm != 0) : (!pcm || pcm % 2 || pcm > 1152000)) return false;
    if (length != LV_VOICE_DR_HEADER + model + transcript + token + pcm) return false;
    *token_at = token ? LV_VOICE_DR_HEADER + model + transcript : 0;
    return true;
}
