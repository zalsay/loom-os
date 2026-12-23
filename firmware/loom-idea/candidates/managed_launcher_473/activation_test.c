#include "activation.h"
#include "esp_iris.h"
#include <CommonCrypto/CommonDigest.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>

static loom431_trial_t trial;
static unsigned owner_lock;
static int64_t esp_timer_get_time(void)
{
    assert(!owner_lock);
    return 40000;
}
#define portENTER_CRITICAL(lock) do { assert(!*(lock)); ++*(lock); } while (0)
#define portEXIT_CRITICAL(lock) do { assert(*(lock) == 1); --*(lock); } while (0)
#include "../managed_launcher_471/observer.inc"

static int slot, vm, session, display, root, touch;
static const loom431_job_t job = {&slot, 7};
static const loom418_owner_t owner = {&vm, &session, &display, &root, &touch, 9};
static const uint64_t new_boot = UINT64_C(0x8070605040302010);
static const loom473_install_t install = {
    .operation = {1, [15] = 2}, .device = {0x47, 0x20, [15] = 0x52},
    .writer_boot = UINT64_C(0x1020304050607080),
};
static uint8_t scratch[LOOM452_PAGE_SIZE], record[LOOM472_RECORD_SIZE], digests[96];
static loom473_verdict_t verdict;
static loom473_boot_grant_t grant;
static esp_iris_status_t iris;
static unsigned reads, status_calls;
static bool io_failed;

bool loom472_sha256(const uint8_t *input, size_t size, uint8_t digest[32])
{
    assert(!owner_lock && size == LOOM472_RECORD_SIZE);
    return CC_SHA256(input, (CC_LONG)size, digest) != NULL;
}

esp_err_t esp_iris_get_status(esp_iris_status_t *out)
{
    assert(!owner_lock);
    ++status_calls;
    *out = iris;
    return ESP_OK;
}

loom451_capture_t loom451_read_recovery(const loom451_expected_image_t *expected)
{
    assert(!owner_lock && (reads == 0 || reads == 2));
    assert(!memcmp(expected->image_sha256, digests + 32, 32));
    assert(!memcmp(expected->elf_sha256, digests + 64, 32));
    ++reads;
    return (loom451_capture_t){.status = LOOM451_RECOVERY_UNVERIFIED,
        .snapshot = {.expected_image = true, .running_addr = LOOM450_MAIN_APP_ADDR,
            .boot_addr = LOOM450_MAIN_APP_ADDR, .active_sequence = 3, .ota = LOOM450_OTA_PENDING}};
}

loom452_keys_t loom452_read_sysmeta(uint8_t page[LOOM452_PAGE_SIZE])
{
    assert(!owner_lock && page == scratch && reads++ == 1);
    return (loom452_keys_t){.status = io_failed ? LOOM452_IO : LOOM452_OK,
        .last_good = {LOOM450_ABSENT, 0}, .target = {LOOM450_PRESENT, LOOM450_MAIN_APP_ADDR}};
}

static void witness(void)
{
    const uint64_t epoch = loom431_frame_begin(&trial, (loom416_owner_t){&session, &display, &root, 9});
    assert(epoch && loom431_frame_done(&trial, epoch, 12, 11, 12, 12, true));
    portENTER_CRITICAL(&owner_lock);
    const uint32_t ticket = loom471_touch_ticket(owner, &touch);
    assert(ticket && loom431_callback_done(&trial, job, owner, ticket, true));
    portEXIT_CRITICAL(&owner_lock);
}

static void prepare(void)
{
    trial = (loom431_trial_t){0};
    loom471_sample_attempted = false;
    io_failed = false;
    reads = status_calls = 0;
    iris = (esp_iris_status_t){.started = true, .lifecycle = ESP_IRIS_LIFECYCLE_RUNNING, .boot_id = new_boot};
    memcpy(iris.device_id, install.device, sizeof(install.device));
    assert(loom431_expect(&trial, 77, job));
    assert(loom431_loaded(&trial, job, &vm, true));
    assert(loom431_renderable(&trial, job, owner, 30, 60));
}

static void read_exact(const char *path, uint8_t *out, size_t size)
{
    FILE *f = fopen(path, "rb");
    assert(f && fread(out, 1, size, f) == size && fgetc(f) == EOF && !ferror(f));
    assert(!fclose(f));
}

static bool run(loom473_task_t *task, const loom473_verdict_t *v, const loom473_boot_grant_t *g,
                const uint8_t *bytes, loom470_readback_t *out)
{
    return loom473_task_run(task, v, g, bytes, LOOM472_RECORD_SIZE, scratch, out);
}

static void reject(const loom473_verdict_t *v, const loom473_boot_grant_t *g, const uint8_t *bytes)
{
    loom473_task_t task = {0};
    loom470_readback_t out = {.captured_ms = 1};
    assert(!run(&task, v, g, bytes, &out) && task.consumed && !out.captured_ms && !reads);
    assert(!run(&task, &verdict, &grant, record, &out) && !reads);
}

int main(int argc, char **argv)
{
    assert(argc == 4);
    verdict = (loom473_verdict_t){.install = install, .code = LOOM473_VERIFIED_INSTALL};
    grant = (loom473_boot_grant_t){.install = install, .exact_new_boot = new_boot};
    read_exact(argv[1], record, sizeof(record));
    read_exact(argv[2], verdict.record_sha256, sizeof(verdict.record_sha256));
    read_exact(argv[3], digests, sizeof(digests));
    loom470_readback_t out;

    prepare();
    witness();
    loom473_task_t task = {0};
    assert(run(&task, &verdict, &grant, record, &out) &&
           reads == 3 && task.consumed && out.captured_ms == 40 && out.boot.iris_boot == new_boot);
    assert(!run(&task, &verdict, &grant, record, &out) && reads == 3 && !out.captured_ms);
    assert(loom431_observe(&trial) == LOOM431_OPEN);
    puts("PASS one verified install and exact boot reach the real 472/471 read-only path once");

    prepare();
    witness();
    loom473_verdict_t wrong_verdict = verdict;
    wrong_verdict.code = LOOM473_NOT_VERIFIED;
    reject(NULL, &grant, record);
    reject(&verdict, NULL, record);
    reject(&wrong_verdict, &grant, record);
    loom473_boot_grant_t wrong_grant = grant;
    wrong_grant.install.operation[15] ^= 1;
    reject(&verdict, &wrong_grant, record);
    wrong_grant = grant;
    wrong_grant.install.device[15] ^= 1;
    reject(&verdict, &wrong_grant, record);
    wrong_grant = grant;
    ++wrong_grant.install.writer_boot;
    reject(&verdict, &wrong_grant, record);
    wrong_grant = grant;
    wrong_grant.exact_new_boot = install.writer_boot;
    reject(&verdict, &wrong_grant, record);
    assert(!status_calls);
    puts("PASS missing or unverified verdict, mixed install binding and writer boot stop before Iris");

    uint8_t changed[LOOM472_RECORD_SIZE];
    for (unsigned i = 8; i <= 104; i += 16) {
        memcpy(changed, record, sizeof(changed));
        changed[i] ^= 1;
        reject(&verdict, &grant, changed);
    }
    assert(!status_calls);
    puts("PASS record identity and digest changes cannot replace the independent verdict");

    iris.boot_id = new_boot + 1;
    reject(&verdict, &grant, record);
    iris.boot_id = new_boot;
    iris.device_id[15] ^= 1;
    reject(&verdict, &grant, record);
    assert(status_calls == 2 && !loom471_sample_attempted);
    puts("PASS ungranted later boot or other local board cannot sample storage");

    prepare();
    task = (loom473_task_t){0};
    assert(!run(&task, &verdict, &grant, record, &out) && !reads && task.consumed);
    witness();
    assert(!run(&task, &verdict, &grant, record, &out) && !reads);
    prepare();
    witness();
    task = (loom473_task_t){0};
    io_failed = true;
    assert(!run(&task, &verdict, &grant, record, &out) && reads >= 2 && !out.captured_ms);
    const unsigned failed_reads = reads;
    io_failed = false;
    assert(!run(&task, &verdict, &grant, record, &out) && reads == failed_reads);
    puts("PASS missing frame/touch proof or read I/O failure cannot trigger a retry");
    return 0;
}
