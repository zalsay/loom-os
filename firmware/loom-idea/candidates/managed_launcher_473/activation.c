#include "activation.h"
#include <string.h>

/* LIR4 v1 identity offsets in the frozen 472 record. 472 still validates
 * the complete format and the independently pinned digest before reads. */
enum { RECORD_DEVICE = 8, RECORD_WRITER = 24 };
_Static_assert(LOOM472_RECORD_SIZE == 136u, "LIR4 layout drift");

static bool present(const uint8_t *bytes, size_t n)
{
    for (size_t i = 0; i < n; ++i)
        if (bytes[i]) return true;
    return false;
}

static bool same_install(const loom473_install_t *a, const loom473_install_t *b)
{
    return a->writer_boot && a->writer_boot == b->writer_boot &&
           present(a->operation, sizeof(a->operation)) &&
           present(a->device, sizeof(a->device)) &&
           !memcmp(a->operation, b->operation, sizeof(a->operation)) &&
           !memcmp(a->device, b->device, sizeof(a->device));
}

bool loom473_task_run(loom473_task_t *task, const loom473_verdict_t *verdict,
                      const loom473_boot_grant_t *grant, const uint8_t *record,
                      size_t size, uint8_t scratch[LOOM452_PAGE_SIZE],
                      loom470_readback_t *out)
{
    if (out) *out = (loom470_readback_t){0};
    if (!task || task->consumed) return false;
    task->consumed = true;
    if (!out || !scratch || !record || size != LOOM472_RECORD_SIZE ||
            !verdict || verdict->code != LOOM473_VERIFIED_INSTALL || !grant ||
            !same_install(&verdict->install, &grant->install) ||
            !grant->exact_new_boot || grant->exact_new_boot == verdict->install.writer_boot ||
            !present(verdict->record_sha256, sizeof(verdict->record_sha256)))
        return false;

    uint8_t local[LOOM472_RECORD_SIZE], writer[8];
    memcpy(local, record, sizeof(local));
    for (size_t i = 0; i < sizeof(writer); ++i)
        writer[i] = (uint8_t)(verdict->install.writer_boot >> (8u * i));
    if (memcmp(local + RECORD_DEVICE, verdict->install.device, sizeof(verdict->install.device)) ||
            memcmp(local + RECORD_WRITER, writer, sizeof(writer)))
        return false;

    loom472_activation_t pin = {.activated_iris_boot = grant->exact_new_boot};
    memcpy(pin.record_sha256, verdict->record_sha256, sizeof(pin.record_sha256));
    return loom472_observe_bound(&pin, local, sizeof(local), scratch, out);
}
