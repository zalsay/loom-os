#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include "voice_wire.h"

static size_t written;
static bool emit(void *unused, const void *p, size_t count)
{
    (void)unused;
    written += count;
    return fwrite(p, 1, count, stdout) == count;
}

static bool reject(void *unused, const void *p, size_t count)
{
    (void)unused;
    (void)p;
    (void)count;
    return false;
}

int main(int argc, char **argv)
{
    if (argc == 2) {
        const size_t pcm = (size_t)strtoul(argv[1], NULL, 10);
        assert(lv_voice_body_length(pcm));
        uint8_t *wav = malloc(LV_VOICE_WAV_HEADER + pcm);
        assert(wav);
        for (size_t i = 0; i < pcm; ++i) wav[LV_VOICE_WAV_HEADER + i] = i & 255;
        assert(lv_voice_write_body(emit, NULL, wav, pcm));
        assert(written == lv_voice_body_length(pcm));
        free(wav);
        return 0;
    }
    assert(!lv_voice_body_length(0) && !lv_voice_body_length(1));
    assert(!lv_voice_body_length(LV_VOICE_PCM_LIMIT + 2));
    uint8_t sample[LV_VOICE_WAV_HEADER + 2] = {0};
    assert(!lv_voice_write_body(reject, NULL, sample, 2));
    uint8_t head[] = {'D','R','0','1', 0,0,0,3, 0,0,0,4, 0,0,0,0, 0,0,0,6};
    size_t token;
    assert(lv_voice_response(head, 33, &token) && token == 0);
    assert(!lv_voice_response(head, 32, &token));
    assert(!lv_voice_response(head, 34, &token));
    head[19] = 5;
    assert(!lv_voice_response(head, 32, &token));
    head[15] = 64;
    assert(!lv_voice_response(head, 96, &token));
    head[19] = 0;
    assert(lv_voice_response(head, 91, &token) && token == 27);
    head[11] = 0;
    assert(!lv_voice_response(head, 87, &token));
    head[0] = 'X';
    assert(!lv_voice_response(head, 91, &token));
    puts("PASS DR01 final/continuation framing and malformed lengths");
}
