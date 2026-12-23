#include "loom_diag_contract.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

int main(void)
{
    const uint8_t selector = LOOM_DIAG_DETAIL_SELECTOR;
    uint8_t out[LOOM_DIAG_DETAIL_WIRE_SIZE];
    loom_diag_status_t status = {
        .state = LOOM_DIAG_FAILED, .result = 6, .generation = 100, .ticket = 900,
    };
    loom_diag_note_esp(&status.failure, LOOM_PHASE_FRAME_ARM, 0);
    loom_diag_note_esp(&status.failure, LOOM_PHASE_SCREEN_LOAD, -257);
    loom_diag_note(&status.failure, LOOM_PHASE_FRAME_POLL, LOOM_REASON_DEADLINE, 0);
    loom_diag_note_esp(&status.failure, LOOM_PHASE_FRAME_FLUSH, 271);
    assert(status.failure.phase == LOOM_PHASE_SCREEN_LOAD && status.failure.error == -257);
    assert(loom_diag_readout(&status, &selector, 1, out, sizeof(out)) == sizeof(out));
    const uint8_t v2[24] = {0, 2, 3, 6, [16] = 23, [17] = 1, [20] = 0xff,
                            [21] = 0xfe, [22] = 0xff, [23] = 0xff};
    assert(!memcmp(out, v2, sizeof(v2)));
    puts("PASS first failure retained; negative code and no failed frame receipt");

    const uint8_t v1[16] = {0, 1, 3, 6};
    assert(loom_diag_readout(&status, NULL, 0, out, sizeof(v1)) == sizeof(v1));
    assert(!memcmp(out, v1, sizeof(v1)));
    assert(loom_diag_readout(&status, &selector, 1, out, sizeof(v1)) == 0);
    assert(loom_diag_readout(&status, NULL, 1, out, sizeof(out)) == 0);
    uint8_t bad[] = {1, 2};
    assert(loom_diag_readout(&status, bad, 1, out, sizeof(out)) == 0);
    assert(loom_diag_readout(&status, bad, 2, out, sizeof(out)) == 0);
    puts("PASS 492 wire compatibility, selector and capacity checks");

    status = (loom_diag_status_t){.state = LOOM_DIAG_TIMEOUT, .result = 5};
    loom_diag_note(&status.failure, LOOM_PHASE_FRAME_POLL, LOOM_REASON_DEADLINE, 0);
    assert(loom_diag_readout(&status, &selector, 1, out, sizeof(out)) == sizeof(out));
    const uint8_t timeout[24] = {0, 2, 4, 5, [16] = 24, [17] = 4};
    assert(!memcmp(out, timeout, sizeof(timeout)));
    puts("PASS synthetic timeout has no invented backend error");

    status = (loom_diag_status_t){.state = LOOM_DIAG_COMPLETE,
        .generation = 0x12345678, .ticket = UINT64_C(0x102030405060708)};
    const uint8_t complete[24] = {0, 2, 2, 0, 0x78, 0x56, 0x34, 0x12,
                                 8, 7, 6, 5, 4, 3, 2, 1};
    assert(loom_diag_readout(&status, &selector, 1, out, sizeof(out)) == sizeof(out));
    assert(!memcmp(out, complete, sizeof(complete)));
    status.ticket = 0;
    assert(loom_diag_readout(&status, &selector, 1, out, sizeof(out)) == sizeof(out));
    assert(out[2] == LOOM_DIAG_FAILED && out[16] == LOOM_PHASE_RENDER_ENTRY &&
           out[17] == LOOM_REASON_RECEIPT && out[4] == 0);
    status = (loom_diag_status_t){.state = LOOM_DIAG_INITIALIZING, .result = 4};
    assert(loom_diag_readout(&status, &selector, 1, out, sizeof(out)) == sizeof(out));
    const uint8_t starting[24] = {0, 2, 1, 4};
    assert(!memcmp(out, starting, sizeof(starting)));
    puts("PASS initializing and complete states; missing ticket fails closed");
    return 0;
}
