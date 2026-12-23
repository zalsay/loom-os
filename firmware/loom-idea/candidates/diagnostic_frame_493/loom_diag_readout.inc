/* Opt-in v2 on the existing method: no registrations and no side effects. */
enum { LOOM_DIAG_DETAIL_SELECTOR = 2, LOOM_DIAG_DETAIL_WIRE_SIZE = 24 };

static inline size_t loom_diag_readout(const loom_diag_status_t *s,
    const uint8_t *request, size_t request_size, uint8_t *out, size_t capacity)
{
    const bool detail = request_size == 1 && request &&
                        request[0] == LOOM_DIAG_DETAIL_SELECTOR;
    if (request_size && !detail) return 0;
    const size_t size = detail ? LOOM_DIAG_DETAIL_WIRE_SIZE : LOOM_DIAG_WIRE_SIZE;
    if (capacity < size) return 0;
    loom_diag_encode(s, out);
    if (!detail) return size;

    out[1] = 2;
    loom_diag_failure_t failure = {0};
    if (out[2] == LOOM_DIAG_FAILED || out[2] == LOOM_DIAG_TIMEOUT) {
        failure = s->failure;
        loom_diag_note(&failure, LOOM_PHASE_RENDER_ENTRY, LOOM_REASON_RECEIPT, 0);
    }
    out[16] = failure.phase;
    out[17] = failure.reason;
    out[18] = out[19] = 0; /* Reserved. */
    const uint32_t wire_error = (uint32_t)failure.error;
    for (size_t i = 0; i < 4; ++i)
        out[20 + i] = (uint8_t)(wire_error >> (8 * i));
    return size;
}
