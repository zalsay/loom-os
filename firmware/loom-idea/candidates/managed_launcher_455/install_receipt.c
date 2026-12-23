#include "install_receipt.h"
#include <string.h>

static uint32_t u32le(const uint8_t *p)
{
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

static bool nonzero(const uint8_t *p)
{
    for (unsigned i = 0; i < 32; ++i)
        if (p[i]) return true;
    return false;
}

bool loom455_bind_receipt(const loom455_handoff_t *handoff, loom451_expected_image_t *expected)
{
    if (!expected) return false;
    *expected = (loom451_expected_image_t){0};
    static const uint8_t domain[8] = {'L', 'O', 'O', 'M', 'I', 'R', 1, 0};
    if (!handoff || handoff->length != LOOM455_RECEIPT_SIZE || handoff->trusted_key[0] != 4)
        return false;
    const uint8_t *p = handoff->receipt;
    if (memcmp(p, domain, sizeof(domain)) || u32le(p + 8) != LOOM450_MAIN_APP_ADDR ||
        u32le(p + 12) != LOOM455_MAIN_APP_SIZE || !nonzero(p + 16) || !nonzero(p + 48) ||
        !loom455_verify_signature(handoff) || !loom455_boot_matches(u32le(p + 8), u32le(p + 12), p + 48))
        return false;
    memcpy(expected->image_sha256, p + 16, sizeof(expected->image_sha256));
    memcpy(expected->elf_sha256, p + 48, sizeof(expected->elf_sha256));
    return true;
}
