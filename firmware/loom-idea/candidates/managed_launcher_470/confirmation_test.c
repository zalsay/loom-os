#include "confirmation.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

static int slot, vm, session, display, root, pointer;
static const loom431_job_t job = {&slot, 7};
static const loom418_owner_t owner = {&vm, &session, &display, &root, &pointer, 9};
static const loom416_owner_t renderer = {&session, &display, &root, 9};
/* Intentionally different counters: the request carries the native trial
 * number, while the telemetry and install binding carry Iris's boot ID. */
static const loom_launcher_epoch_t epoch = {77, 7, 9};
static const loom470_approval_t approval = {
    .writer_boot = 200,
    .expected = {.device_id = {[0] = 1, [15] = 2}, .iris_boot = 201,
        .image = {.elf_sha256 = {[0] = 3, [31] = 4}, .image_sha256 = {[0] = 5, [31] = 6}}},
};
static loom451_capture_t ota[2];
static loom452_keys_t meta;
static unsigned reads;
static uint8_t scratch[LOOM452_PAGE_SIZE];

loom451_capture_t loom451_read_recovery(const loom451_expected_image_t *image)
{
    assert(!memcmp(image->elf_sha256, approval.expected.image.elf_sha256, 32));
    assert(!memcmp(image->image_sha256, approval.expected.image.image_sha256, 32));
    assert(reads == 0 || reads == 2);
    const unsigned index = reads / 2;
    ++reads;
    return ota[index];
}

loom452_keys_t loom452_read_sysmeta(uint8_t page[LOOM452_PAGE_SIZE])
{
    assert(page == scratch && reads == 1);
    ++reads;
    return meta;
}

static void capture(loom450_ota_state_t state, bool consistent)
{
    reads = 0;
    ota[0] = ota[1] = (loom451_capture_t){.status = LOOM451_RECOVERY_UNVERIFIED,
        .snapshot = {.expected_image = true, .running_addr = LOOM450_MAIN_APP_ADDR,
            .boot_addr = LOOM450_MAIN_APP_ADDR, .active_sequence = 5, .ota = state}};
    meta = (loom452_keys_t){.status = LOOM452_OK,
        .last_good = {consistent ? LOOM450_PRESENT : LOOM450_ABSENT, consistent ? LOOM450_MAIN_APP_ADDR : 0},
        .target = {LOOM450_PRESENT, consistent ? 0 : LOOM450_MAIN_APP_ADDR}};
}

static loom470_readback_t readback(loom450_ota_state_t state, bool consistent, uint64_t ms)
{
    capture(state, consistent);
    loom470_readback_t r;
    assert(loom470_sample(&approval.expected, ms, scratch, &r) && reads == 3);
    return r;
}

static void launch(loom431_trial_t *t, bool frame, bool input)
{
    *t = (loom431_trial_t){0};
    assert(loom431_expect(t, epoch.boot, job));
    assert(loom431_loaded(t, job, &vm, true));
    assert(loom431_renderable(t, job, owner, 30, 60));
    if (frame) {
        uint64_t n = loom431_frame_begin(t, renderer);
        assert(n && loom431_frame_done(t, n, 12, 11, 12, 12, true));
    }
    if (input) {
        assert(frame); /* Same frame-first order as the 449 native callback. */
        uint32_t ticket = loom431_touch(t, owner, &pointer, true, true);
        assert(ticket && loom431_callback_done(t, job, owner, ticket, true));
    }
}

static bool start(loom470_confirmation_t *f, loom431_trial_t *t, const loom470_readback_t *before)
{
    return loom470_begin(f, t, &approval, &approval.expected, before, epoch, job, owner, 40);
}

static loom470_result_t finish(loom470_confirmation_t *f, const loom470_readback_t *after, bool ok)
{
    return loom470_finish(f, &approval.expected, after, ok, job, owner, 50);
}

int main(void)
{
    loom470_confirmation_t f = {0};
    loom431_trial_t t;
    const loom470_readback_t before = readback(LOOM450_OTA_PENDING, false, 37);
    const loom470_readback_t after = readback(LOOM450_OTA_VALID, true, 45);
    launch(&t, true, true);
    assert(start(&f, &t, &before) && !start(&f, &t, &before));
    loom470_result_t r = finish(&f, &after, true);
    assert(r.completed && r.readback == LOOM450_WRITE_VERIFIED && r.would_allow_health);
    assert(!finish(&f, &after, true).completed && !start(&f, &t, &before));
    puts("PASS exact native proof and matching readback permit one rehearsal only");

    f = (loom470_confirmation_t){0};
    launch(&t, false, false);
    assert(!start(&f, &t, &before));
    launch(&t, true, false);
    const uint32_t ticket = loom431_touch(&t, owner, &pointer, true, true);
    assert(ticket && !loom431_callback_done(&t, job, owner, ticket, false));
    assert(!start(&f, &t, &before));
    puts("PASS missing frame and failed input cannot claim work");

    launch(&t, true, true);
    assert(!loom470_begin(&f, &t, NULL, &approval.expected, &before, epoch, job, owner, 40));
    loom470_approval_t stale = approval;
    stale.writer_boot = stale.expected.iris_boot;
    assert(!loom470_begin(&f, &t, &stale, &approval.expected, &before, epoch, job, owner, 40));
    loom470_readback_t other = before;
    other.boot.device_id[15] ^= 1;
    assert(!start(&f, &t, &other));
    other = before; other.boot.image.elf_sha256[31] ^= 1;
    assert(!start(&f, &t, &other));
    other = before; other.boot.image.image_sha256[31] ^= 1;
    assert(!start(&f, &t, &other));
    other = before; other.captured_ms = 29;
    assert(!start(&f, &t, &other) && !start(&f, &t, &after));
    assert(!loom470_begin(&f, &t, &approval, &approval.expected, &before,
                          (loom_launcher_epoch_t){201, 7, 9}, job, owner, 40));
    assert(f.phase == LOOM470_UNUSED);
    puts("PASS absent approval, stale boot, board, image, sample and wrong counter denied");

    const loom470_readback_t partial = readback(LOOM450_OTA_VALID, false, 45);
    launch(&t, true, true);
    assert(start(&f, &t, &before));
    r = finish(&f, &partial, true);
    assert(r.completed && r.readback == LOOM450_PARTIAL_COMMIT && !r.would_allow_health);
    assert(!finish(&f, &after, true).completed);
    f = (loom470_confirmation_t){0};
    launch(&t, true, true);
    assert(start(&f, &t, &before));
    r = finish(&f, &after, false);
    assert(r.completed && r.readback == LOOM450_WRITE_FAILED && !r.would_allow_health);
    puts("PASS partial commit and API error never permit health or a replay");

    for (unsigned i = 0; i < 4; ++i) {
        f = (loom470_confirmation_t){0};
        launch(&t, true, true);
        assert(start(&f, &t, &before));
        other = after;
        switch (i) {
        case 0: ++other.snapshot.active_sequence; break;
        case 1: --other.boot.iris_boot; break;
        case 2: other.captured_ms = 39; break;
        case 3: other.snapshot.last_good.state = LOOM450_UNREAD; break;
        }
        r = finish(&f, &other, true);
        assert(r.completed && r.readback == LOOM450_WRITE_UNVERIFIED && !r.would_allow_health);
    }
    puts("PASS stale, unknown or mismatched readback stays unverified");

    for (unsigned i = 0; i < 3; ++i) {
        f = (loom470_confirmation_t){0};
        launch(&t, true, true);
        assert(start(&f, &t, &before));
        loom418_owner_t live = owner;
        if (i == 0) loom431_lease_revoked(&t, &session, 9);
        if (i == 1) live.vm = &root;
        r = loom470_finish(&f, &approval.expected, &after, true, job, live, i == 2 ? 60 : 50);
        assert(r.completed && r.readback == LOOM450_WRITE_VERIFIED && !r.would_allow_health);
    }
    puts("PASS durable outcome remains visible but revocation, owner change or expiry blocks health");

    capture(LOOM450_OTA_PENDING, false);
    ++ota[1].snapshot.active_sequence;
    assert(!loom470_sample(&approval.expected, 37, scratch, &other) && reads == 3 && !other.captured_ms);
    capture(LOOM450_OTA_PENDING, false);
    meta.status = LOOM452_IO;
    assert(!loom470_sample(&approval.expected, 37, scratch, &other) && reads == 2 && !other.captured_ms);
    puts("PASS the readback adapter rejects changing OTA state and metadata I/O failure");
    return 0;
}
