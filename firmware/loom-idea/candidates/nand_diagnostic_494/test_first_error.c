#include <assert.h>
#include <stdio.h>
#include <string.h>

#include "loom_diag_contract.h"
#include "loom_nand_first_error.inc"

static loom_diag_status_t read_failure(void)
{
    loom_diag_status_t state = {.state = LOOM_DIAG_FAILED, .result = 6};
    uint8_t phase = 0;
    int32_t first = mosaico_nand_flash_first_init_error(&phase);
    loom_diag_note_esp(&state.failure, phase, first);
    loom_diag_note_esp(&state.failure, LOOM_PHASE_NAND_OWNER, 0x7fffd);
    return state;
}

int main(void)
{
    assert(LOOM_PHASE_FRAME_COMMIT == 29 && LOOM_PHASE_NAND_ARGUMENT == 30);
    assert(LOOM_PHASE_NAND_LITTLEFS_MOUNT == 38);
    remember_nand_failure(LOOM_PHASE_NAND_SPI, 0);
    uint8_t phase = 99;
    assert(mosaico_nand_flash_first_init_error(&phase) == 0 && phase == 0);
    loom_diag_status_t state = read_failure();
    assert(state.failure.phase == LOOM_PHASE_NAND_OWNER && state.failure.error == 0x7fffd);
    puts("PASS no leaf error preserves Board Manager fallback");

    remember_nand_failure(LOOM_PHASE_NAND_WL_BDL, -257);
    remember_nand_failure(LOOM_PHASE_NAND_LITTLEFS_MOUNT, 0x101);
    state = read_failure();
    assert(state.failure.phase == LOOM_PHASE_NAND_WL_BDL && state.failure.error == -257);
    assert(mosaico_nand_flash_first_init_error(NULL) == -257);
    puts("PASS first signed leaf error survives cleanup and wrapper error");

    uint8_t v1[16], v2[24], selector = 2;
    assert(loom_diag_readout(&state, NULL, 0, v1, sizeof(v1)) == sizeof(v1));
    assert(loom_diag_readout(&state, &selector, 1, v2, sizeof(v2)) == sizeof(v2));
    assert(v1[0] == v2[0] && v1[1] == 1 && v2[1] == 2);
    assert(memcmp(v1 + 2, v2 + 2, 14) == 0 && v2[2] == 3 && v2[3] == 6);
    assert(v2[16] == 37 && v2[17] == 1 && !v2[18] && !v2[19]);
    assert(v2[20] == 255 && v2[21] == 254 && v2[22] == 255 && v2[23] == 255);
    puts("PASS v1 bytes, v2 phase and signed wire error");
}
