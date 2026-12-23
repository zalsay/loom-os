#include "observer.h"
#include <assert.h>
#include <stdio.h>

static loom431_trial_t trial;
static unsigned owner_lock;
static int64_t now_us;
static int64_t esp_timer_get_time(void)
{
    assert(!owner_lock);
    return now_us;
}

#define portENTER_CRITICAL(lock) do { assert(!*(lock)); ++*(lock); } while (0)
#define portEXIT_CRITICAL(lock) do { assert(*(lock) == 1); --*(lock); } while (0)
#include "observer.inc"

static int slot, vm, session, display, root, touch;
static const loom431_job_t job = {&slot, 7};
static const loom418_owner_t owner = {&vm, &session, &display, &root, &touch, 9};
static const loom470_boot_t identity = {.device_id = {[15] = 74}, .iris_boot = 53,
    .image = {.elf_sha256 = {[31] = 3}, .image_sha256 = {[31] = 4}}};
static uint8_t scratch[LOOM452_PAGE_SIZE];
static esp_iris_status_t iris;
static unsigned reads;
static enum { STABLE, REVOKE, NEW_BOOT, EXPIRE, IO_ERROR } change;

esp_err_t esp_iris_get_status(esp_iris_status_t *out)
{
    assert(!owner_lock);
    *out = iris;
    return ESP_OK;
}

loom451_capture_t loom451_read_recovery(const loom451_expected_image_t *expected)
{
    assert(!owner_lock && (reads == 0 || reads == 2));
    assert(!memcmp(expected->elf_sha256, identity.image.elf_sha256, 32));
    assert(!memcmp(expected->image_sha256, identity.image.image_sha256, 32));
    ++reads;
    return (loom451_capture_t){.status = LOOM451_RECOVERY_UNVERIFIED,
        .snapshot = {.expected_image = true, .running_addr = LOOM450_MAIN_APP_ADDR,
            .boot_addr = LOOM450_MAIN_APP_ADDR, .active_sequence = 3, .ota = LOOM450_OTA_PENDING}};
}

loom452_keys_t loom452_read_sysmeta(uint8_t page[LOOM452_PAGE_SIZE])
{
    assert(page == scratch && !owner_lock && reads++ == 1);
    if (change == REVOKE) {
        portENTER_CRITICAL(&owner_lock);
        loom431_lease_revoked(&trial, &session, 9);
        portEXIT_CRITICAL(&owner_lock);
    }
    if (change == NEW_BOOT) ++iris.boot_id;
    if (change == EXPIRE) now_us = 60000;
    return (loom452_keys_t){.status = change == IO_ERROR ? LOOM452_IO : LOOM452_OK,
        .last_good = {LOOM450_ABSENT, 0}, .target = {LOOM450_PRESENT, LOOM450_MAIN_APP_ADDR}};
}

static uint32_t click(void)
{
    portENTER_CRITICAL(&owner_lock);
    uint32_t ticket = loom471_touch_ticket(owner, &touch);
    portEXIT_CRITICAL(&owner_lock);
    return ticket;
}

static void prepare(void)
{
    trial = (loom431_trial_t){0};
    loom471_sample_attempted = false;
    iris = (esp_iris_status_t){.started = true, .lifecycle = ESP_IRIS_LIFECYCLE_RUNNING,
        .boot_id = identity.iris_boot};
    memcpy(iris.device_id, identity.device_id, sizeof(iris.device_id));
    now_us = 40000;
    reads = 0;
    change = STABLE;
    assert(loom431_expect(&trial, 77, job));
    assert(loom431_loaded(&trial, job, &vm, true));
    assert(loom431_renderable(&trial, job, owner, 30, 60));
}

static void frame(void)
{
    const uint64_t epoch = loom431_frame_begin(&trial, (loom416_owner_t){&session, &display, &root, 9});
    assert(epoch && loom431_frame_done(&trial, epoch, 12, 11, 12, 12, true));
}

static void touch_done(void)
{
    const uint32_t ticket = click();
    assert(ticket && loom431_callback_done(&trial, job, owner, ticket, true));
}

int main(void)
{
    loom470_readback_t out;
    prepare();
    assert(!click() && !loom471_observe(&identity, scratch, &out) && !reads);
    frame();
    assert(!loom471_observe(&identity, scratch, &out) && !reads && !loom471_sample_attempted);
    touch_done();
    assert(loom471_observe(&identity, scratch, &out) && reads == 3 && out.captured_ms == 40);
    assert(loom450_observe(out.snapshot) == LOOM450_PENDING && loom431_observe(&trial) == LOOM431_OPEN);
    assert(!loom471_observe(&identity, scratch, &out) && reads == 3 && !out.captured_ms);
    puts("PASS frame-before-touch proof; one read-only attempt; no trial consumption");

    prepare();
    frame();
    touch_done();
    loom470_boot_t mismatch = identity;
    mismatch.device_id[15] ^= 1;
    assert(!loom471_observe(&mismatch, scratch, &out) && !reads);
    mismatch = identity;
    mismatch.iris_boot = trial.boot;
    assert(!loom471_observe(&mismatch, scratch, &out) && !reads && !loom471_sample_attempted);
    puts("PASS mismatched board and wrong boot domain cannot initiate storage reads");

    for (int failure = REVOKE; failure <= IO_ERROR; ++failure) {
        prepare();
        frame();
        touch_done();
        change = failure;
        assert(!loom471_observe(&identity, scratch, &out) && !out.captured_ms &&
               !out.snapshot.active_sequence && loom471_sample_attempted && reads >= 2);
        const unsigned completed = reads;
        assert(!loom471_observe(&identity, scratch, &out) && reads == completed);
    }
    puts("PASS revocation, boot change, expiry and I/O failure discard the sample without retry");
}
