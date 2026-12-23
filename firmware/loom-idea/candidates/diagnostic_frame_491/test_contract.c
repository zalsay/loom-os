#include "loom_diag_contract.h"
#include "esp_err.h"
#include <assert.h>
#include <stdio.h>

esp_err_t __wrap_esp_iris_platform_mark_healthy(void);

int main(void)
{
    loom_diag_raster_t raster = {.width = 480, .height = 480};
    assert(!loom_diag_full(&raster));
    loom_diag_accept_tile(&raster, 0, 0, 479, 199);
    assert(!loom_diag_full(&raster));
    loom_diag_accept_tile(&raster, 0, 200, 479, 479);
    assert(loom_diag_full(&raster));
    for (int variant = 0; variant < 3; ++variant) {
        raster = (loom_diag_raster_t){.width = 480, .height = 480};
        loom_diag_accept_tile(&raster, 0, 0, 479, 199);
        loom_diag_accept_tile(&raster, 0, 199 + variant * 2,
                              variant == 2 ? 478 : 479, 479);
        assert(raster.rejected && !loom_diag_full(&raster));
    }
    raster = (loom_diag_raster_t){.width = 480, .height = 480};
    loom_diag_accept_tile(&raster, 0, 0, 478, 479);
    assert(!loom_diag_full(&raster));
    puts("PASS contiguous full-width raster only");

    assert(loom_diag_ticket_done(9, 8, 9, 9, 9));
    assert(!loom_diag_ticket_done(9, 9, 9, 9, 9));
    assert(!loom_diag_ticket_done(9, 8, 8, 9, 9));
    assert(!loom_diag_ticket_done(9, 8, 9, 8, 9));
    assert(!loom_diag_ticket_done(9, 8, 9, 9, 8));
    assert(!loom_diag_ticket_done(9, 8, 9, 10, 10));
    puts("PASS exact fresh submitted/transferred/presented ticket only");

    uint8_t out[LOOM_DIAG_WIRE_SIZE];
    loom_diag_status_t s = {.state = LOOM_DIAG_COMPLETE, .generation = 0x01020304,
                            .ticket = UINT64_C(0x0102030405060708)};
    loom_diag_encode(&s, out);
    assert(out[0] == 0 && out[1] == 1 && out[2] == LOOM_DIAG_COMPLETE && out[3] == 0);
    assert(out[4] == 4 && out[7] == 1 && out[8] == 8 && out[15] == 1);
    for (int state = LOOM_DIAG_INITIALIZING; state <= LOOM_DIAG_TIMEOUT; ++state) {
        s.state = state;
        s.result = 5;
        loom_diag_encode(&s, out);
        assert(out[2] == (state == LOOM_DIAG_COMPLETE ? LOOM_DIAG_FAILED : state));
        for (size_t i = 4; i < sizeof(out); ++i) assert(out[i] == 0);
    }
    s = (loom_diag_status_t){.state = LOOM_DIAG_COMPLETE, .generation = 2};
    loom_diag_encode(&s, out);
    assert(out[2] == LOOM_DIAG_FAILED && out[4] == 0);
    puts("PASS read result and diagnostic result separated; failed/invalid receipt suppressed");

    assert(__wrap_esp_iris_platform_mark_healthy() == ESP_ERR_INVALID_STATE);
    puts("PASS diagnostic OTA deny returns hard error");
    return 0;
}
