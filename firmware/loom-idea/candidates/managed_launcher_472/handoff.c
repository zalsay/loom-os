#include "handoff.h"
#include "esp_iris.h"
#include <string.h>

enum {
    DEVICE = 8, OLD_BOOT = 24, IMAGE_BYTES = 32, RESERVED = 36,
    BIN_SHA256 = 40, SDK_SHA256 = 72, ELF_SHA256 = 104,
};
_Static_assert(ELF_SHA256 + 32u == LOOM472_RECORD_SIZE, "record size drift");

static uint64_t read_le(const uint8_t *p, size_t n)
{
    uint64_t value = 0;
    for (size_t i = 0; i < n; ++i) value |= (uint64_t)p[i] << (8u * i);
    return value;
}

static bool nonzero(const uint8_t *p, size_t n)
{
    for (size_t i = 0; i < n; ++i) if (p[i]) return true;
    return false;
}

bool loom472_observe_bound(const loom472_activation_t *activation, const uint8_t *record, size_t size,
                           uint8_t scratch[LOOM452_PAGE_SIZE], loom470_readback_t *out)
{
    if (!out) return false;
    *out = (loom470_readback_t){0};
    if (!activation || !activation->activated_iris_boot ||
            !nonzero(activation->record_sha256, 32) || !record || !scratch ||
            size != LOOM472_RECORD_SIZE) return false;

    /* Verify and interpret the same copy. Neither untrusted input fields nor
     * the digest computed from them can replace the independently stored pin. */
    const loom472_activation_t pin = *activation;
    uint8_t local[LOOM472_RECORD_SIZE], digest[32];
    memcpy(local, record, sizeof(local));
    if (!loom472_sha256(local, sizeof(local), digest) || memcmp(digest, pin.record_sha256, 32) ||
            memcmp(local, "LIR4", 4) || read_le(local + 4, 2) != 1 ||
            read_le(local + 6, 2) != LOOM472_RECORD_SIZE || read_le(local + RESERVED, 4) != 0 ||
            !nonzero(local + DEVICE, 16)) return false;

    const uint64_t size_pinned = read_le(local + IMAGE_BYTES, 4);
    const uint64_t writer = read_le(local + OLD_BOOT, 8);
    if (!writer || writer == pin.activated_iris_boot || size_pinned < 320 || size_pinned > 0x1f0000 ||
            !nonzero(local + BIN_SHA256, 32) || !nonzero(local + SDK_SHA256, 32) ||
            !nonzero(local + ELF_SHA256, 32) || !memcmp(local + BIN_SHA256, local + SDK_SHA256, 32) ||
            !memcmp(local + BIN_SHA256, local + ELF_SHA256, 32) ||
            !memcmp(local + SDK_SHA256, local + ELF_SHA256, 32)) return false;

    esp_iris_status_t iris;
    if (esp_iris_get_status(&iris) != ESP_OK || !iris.started ||
            iris.lifecycle != ESP_IRIS_LIFECYCLE_RUNNING ||
            iris.boot_id != pin.activated_iris_boot || memcmp(iris.device_id, local + DEVICE, 16)) return false;

    loom470_boot_t expected = {.iris_boot = pin.activated_iris_boot};
    memcpy(expected.device_id, local + DEVICE, sizeof(expected.device_id));
    memcpy(expected.image.image_sha256, local + SDK_SHA256, 32);
    memcpy(expected.image.elf_sha256, local + ELF_SHA256, 32);
    /* 471 rechecks board and boot around the sample and owns the attempt. */
    return loom471_observe(&expected, scratch, out);
}
