/* Included by the NAND setup translation unit; written and read by the
 * serialized board startup path, never by the diagnostic RPC directly. */
static uint8_t s_nand_failure_phase;
static int32_t s_nand_failure_error;

static void remember_nand_failure(uint8_t phase, int32_t error)
{
    if (!s_nand_failure_phase && phase && error) {
        s_nand_failure_phase = phase;
        s_nand_failure_error = error;
    }
}

int32_t mosaico_nand_flash_first_init_error(uint8_t *phase)
{
    if (phase) *phase = s_nand_failure_phase;
    return s_nand_failure_error;
}
