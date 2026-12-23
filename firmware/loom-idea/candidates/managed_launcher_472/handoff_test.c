#include "handoff.h"
#include "esp_iris.h"
#include <CommonCrypto/CommonDigest.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>

static esp_iris_status_t iris;
static unsigned status_calls, observer_calls;
static bool hash_error;
static uint8_t scratch[LOOM452_PAGE_SIZE];
static uint8_t expected_digests[96];
/* Fictional identity used only by the host fixture. */
static const uint64_t old_boot = UINT64_C(0x1020304050607080);
static const uint64_t new_boot = UINT64_C(0x8070605040302010);
static const uint8_t device[16] = {0x47, 0x20, [15] = 0x52};

bool loom472_sha256(const uint8_t *input, size_t size, uint8_t digest[32])
{
    assert(size == LOOM472_RECORD_SIZE);
    return !hash_error && CC_SHA256(input, (CC_LONG)size, digest) != NULL;
}

esp_err_t esp_iris_get_status(esp_iris_status_t *s)
{
    ++status_calls;
    *s = iris;
    return ESP_OK;
}

bool loom471_observe(const loom470_boot_t *b, uint8_t *page, loom470_readback_t *out)
{
    assert(page == scratch && b->iris_boot == new_boot &&
           !memcmp(b->device_id, device, sizeof(device)));
    assert(memcmp(b->image.image_sha256, expected_digests, 32) &&
           !memcmp(b->image.image_sha256, expected_digests + 32, 32) &&
           !memcmp(b->image.elf_sha256, expected_digests + 64, 32));
    ++observer_calls;
    *out = (loom470_readback_t){.boot = *b, .captured_ms = 10};
    return true;
}

static void read_exact(const char *path, uint8_t *buffer, size_t n)
{
    FILE *f = fopen(path, "rb");
    assert(f && fread(buffer, 1, n, f) == n && fgetc(f) == EOF && !ferror(f));
    assert(!fclose(f));
}

int main(int argc, char **argv)
{
    assert(argc == 4);
    uint8_t record[LOOM472_RECORD_SIZE], changed[LOOM472_RECORD_SIZE];
    loom472_activation_t pin = {.activated_iris_boot = new_boot};
    read_exact(argv[1], record, sizeof(record));
    read_exact(argv[2], pin.record_sha256, sizeof(pin.record_sha256));
    read_exact(argv[3], expected_digests, sizeof(expected_digests));
    iris = (esp_iris_status_t){.started = true, .lifecycle = ESP_IRIS_LIFECYCLE_RUNNING, .boot_id = new_boot};
    memcpy(iris.device_id, device, sizeof(device));
    loom470_readback_t out;
    assert(loom472_observe_bound(&pin, record, sizeof(record), scratch, &out) &&
           status_calls == 1 && observer_calls == 1 && out.captured_ms == 10);
    puts("PASS Python record binds exact board, activated boot, SDK digest and ELF to the read-only observer");

    assert(!loom472_observe_bound(NULL, record, sizeof(record), scratch, &out) && !out.captured_ms);
    assert(!loom472_observe_bound(&pin, record, sizeof(record) - 1, scratch, &out));
    for (unsigned i = 0; i < sizeof(record); ++i) {
        memcpy(changed, record, sizeof(changed));
        changed[i] ^= 1;
        assert(!loom472_observe_bound(&pin, changed, sizeof(changed), scratch, &out));
    }
    hash_error = true;
    assert(!loom472_observe_bound(&pin, record, sizeof(record), scratch, &out));
    hash_error = false;
    loom472_activation_t malformed = pin;
    memcpy(changed, record, sizeof(changed));
    changed[36] = 1;
    assert(loom472_sha256(changed, sizeof(changed), malformed.record_sha256));
    assert(!loom472_observe_bound(&malformed, changed, sizeof(changed), scratch, &out));
    assert(status_calls == 1 && observer_calls == 1);
    puts("PASS missing pin, wrong length, record mutation, hash failure and invalid reserved byte stop before Iris");

    iris.device_id[15] ^= 1;
    assert(!loom472_observe_bound(&pin, record, sizeof(record), scratch, &out));
    iris.device_id[15] ^= 1;
    iris.boot_id = old_boot;
    loom472_activation_t stale = pin;
    stale.activated_iris_boot = old_boot;
    assert(!loom472_observe_bound(&stale, record, sizeof(record), scratch, &out));
    iris.boot_id = new_boot + 1;
    assert(!loom472_observe_bound(&pin, record, sizeof(record), scratch, &out));
    iris.boot_id = new_boot;
    iris.started = false;
    assert(!loom472_observe_bound(&pin, record, sizeof(record), scratch, &out));
    assert(observer_calls == 1 && !out.captured_ms);
    puts("PASS wrong board, writer boot, non-activated later boot and stopped Iris never sample storage");
    return 0;
}
