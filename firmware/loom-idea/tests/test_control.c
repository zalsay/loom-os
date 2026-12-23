#include "loom_rpc.h"
#include <assert.h>
#include <limits.h>
#include <stdio.h>
#include <string.h>

static loom_control_t c;
static uint32_t id;
static loom_job_t job;
static void reset(uint32_t caps) { loom_control_init(&c, caps); id = 0; }
static int start(uint32_t request) { return loom_control_submit(&c, request, LOOM_OP_START, 0, 100, 100, &id); }
static void submitted(void)
{
    reset(15); assert(start(1) == LOOM_OK); assert(loom_control_take(&c, 101, &job));
    assert(loom_control_finish(&c, id, LOOM_OK) == LOOM_OK);
}
static void unsupported_caps(void)
{
    for (unsigned caps = 0; caps < 15; ++caps) {
        reset(caps); assert(start(1) == LOOM_UNSUPPORTED);
        assert(!c.start_attempted && !c.submitted && !c.runtime_verified);
        if (caps != (LOOM_CAP_DISPLAY | LOOM_CAP_TOUCH)) {
            loom_control_set_diagnostic_start(&c, true);
            assert(start(1) == LOOM_UNSUPPORTED);
        }
    }
}
static void diagnostic_start_admission(void)
{
    reset(LOOM_CAP_DISPLAY | LOOM_CAP_TOUCH);
    assert(loom_control_submit(&c, 1, LOOM_OP_START, 0, 100, 100, &id) == LOOM_UNSUPPORTED);
    loom_control_set_diagnostic_start(&c, true);
    assert(loom_control_submit(&c, 1, LOOM_OP_START, 0, 100, 100, &id) == LOOM_OK);
    assert(c.start_attempted && !c.submitted && !c.runtime_verified);
    assert(loom_control_take(&c, 101, &job));
    assert(loom_control_finish(&c, id, LOOM_OK) == LOOM_OK);
    assert(c.job.state == LOOM_JOB_SUCCEEDED && !c.submitted && !c.runtime_verified);
    assert(c.capabilities == (LOOM_CAP_DISPLAY | LOOM_CAP_TOUCH));
    assert(loom_control_verify_runtime(&c) == LOOM_NOT_READY);
    assert(loom_control_submit(&c, 2, LOOM_OP_START, 0, 100, 100, &id) == LOOM_NOT_READY);
    assert(loom_control_submit(&c, 2, LOOM_OP_TEST, LOOM_TEST_LUA_SMOKE, 100, 100, &id) == LOOM_UNSUPPORTED);
}
static void queued_not_executed(void)
{
    reset(15); assert(start(1) == LOOM_OK);
    assert(c.start_attempted && !c.submitted && !c.runtime_verified);
    assert(c.job.state == LOOM_JOB_QUEUED);
}
static void duplicate_request(void)
{
    reset(15); assert(start(1) == LOOM_OK); uint32_t first = id;
    assert(start(1) == LOOM_DUPLICATE && id == first && c.sequence == 1);
    assert(loom_control_submit(&c, 1, LOOM_OP_TEST, 1, 100, 100, &id) == LOOM_INVALID);
}
static void busy_queue(void)
{
    reset(15); assert(start(1) == LOOM_OK); assert(start(2) == LOOM_BUSY);
    assert(loom_control_take(&c, 101, &job)); assert(start(2) == LOOM_BUSY);
    assert(!loom_control_take(&c, 102, &job));
}
static void expired_consumes_attempt(void)
{
    reset(15); assert(start(1) == LOOM_OK); assert(!loom_control_take(&c, 200, &job));
    assert(c.job.state == LOOM_JOB_FAILED && c.job.result == LOOM_EXPIRED);
    assert(start(2) == LOOM_NOT_READY && !c.submitted);
}
static void failed_start_no_retry(void)
{
    reset(15); assert(start(1) == LOOM_OK); assert(loom_control_take(&c, 101, &job));
    assert(loom_control_finish(&c, id, LOOM_FAILED) == LOOM_OK);
    assert(start(2) == LOOM_NOT_READY);
    assert(loom_control_verify_runtime(&c) == LOOM_NOT_READY);
}
static void submitted_not_verified(void)
{
    submitted(); assert(c.submitted && !c.runtime_verified);
    assert(loom_control_submit(&c, 2, LOOM_OP_TEST, 1, 100, 100, &id) == LOOM_NOT_READY);
    assert(loom_control_verify_runtime(&c) == LOOM_OK && c.runtime_verified);
}
static void fixed_tests_only(void)
{
    submitted(); assert(loom_control_verify_runtime(&c) == LOOM_OK);
    for (unsigned test = 3; test < 1000; ++test)
        assert(loom_control_submit(&c, 2, LOOM_OP_TEST, test, 100, 100, &id) == LOOM_INVALID);
    assert(loom_control_submit(&c, 2, LOOM_OP_TEST, 1, 100, 100, &id) == LOOM_OK);
    assert(loom_control_take(&c, 101, &job)); assert(job.test_id == 1);
    assert(loom_control_finish(&c, id, LOOM_UNSUPPORTED) == LOOM_OK);
    assert(c.job.state == LOOM_JOB_FAILED && c.job.result == LOOM_UNSUPPORTED);
    assert(loom_control_submit(&c, 3, LOOM_OP_TEST, 2, 200, 100, &id) == LOOM_OK);
}
static void input_validation(void)
{
    reset(15);
    assert(start(0) == LOOM_INVALID);
    assert(loom_control_submit(&c, 1, 1, 0, 0, 0, &id) == LOOM_INVALID);
    assert(loom_control_submit(&c, 1, 1, 0, 0, 10001, &id) == LOOM_INVALID);
    assert(loom_control_submit(&c, 1, 1, 0, UINT64_MAX, 1, &id) == LOOM_INVALID);
    assert(loom_control_submit(&c, 1, 1, 1, 0, 1, &id) == LOOM_INVALID);
    assert(loom_control_submit(&c, 1, 99, 0, 0, 1, &id) == LOOM_INVALID);
    assert(!c.start_attempted && c.sequence == 0);
}
static void result_integrity(void)
{
    reset(15); assert(start(1) == LOOM_OK);
    assert(loom_control_finish(&c, id, 0) == LOOM_INVALID);
    assert(loom_control_take(&c, 101, &job));
    assert(loom_control_finish(&c, id + 1, 0) == LOOM_INVALID);
    assert(loom_control_finish(&c, id, 99) == LOOM_INVALID);
    assert(loom_control_finish(&c, id, 0) == LOOM_OK);
    assert(loom_control_finish(&c, id, 0) == LOOM_INVALID);
}
static esp_err_t call(uint16_t method, const uint8_t *p, size_t n, uint8_t *out, size_t cap, size_t *size)
{
    esp_iris_rpc_request_t r = {.service_id = LOOM_IRIS_SERVICE, .method_id = method,
        .request_id = 42, .deadline_ms = 100, .payload = p, .payload_size = n};
    return loom_rpc_dispatch(&c, &r, 100, out, cap, size);
}
static void rpc_status(void)
{
    uint8_t out[20]; size_t size; reset(0);
    assert(call(1, NULL, 0, out, sizeof(out), &size) == ESP_OK && size == 20);
    assert(out[0] == 0 && out[1] == 1 && out[3] == 0 && out[4] == 0 && out[8] == 0);
    reset(15); assert(call(1, NULL, 0, out, sizeof(out), &size) == ESP_OK);
    assert(out[8] == 15 && !c.start_attempted);
}
static void rpc_start_result(void)
{
    uint8_t out[20], p[] = {1, 0, 0, 0}; size_t size; reset(15);
    assert(call(2, NULL, 0, out, 20, &size) == ESP_OK && size == 8 && out[0] == LOOM_OK && out[4] == 1);
    assert(call(4, p, 4, out, 20, &size) == ESP_OK && size == 8 && out[1] == LOOM_JOB_QUEUED);
    assert(loom_control_take(&c, 101, &job)); assert(loom_control_finish(&c, 1, 0) == LOOM_OK);
    assert(call(4, p, 4, out, 20, &size) == ESP_OK && out[1] == LOOM_JOB_SUCCEEDED);
    p[0] = 2; assert(call(4, p, 4, out, 20, &size) == ESP_OK && out[0] == LOOM_INVALID);
}
static void rpc_diagnostic_start_result(void)
{
    uint8_t out[20], p[] = {1, 0, 0, 0}; size_t size;
    reset(LOOM_CAP_DISPLAY | LOOM_CAP_TOUCH);
    loom_control_set_diagnostic_start(&c, true);
    assert(call(LOOM_RPC_START, NULL, 0, out, 20, &size) == ESP_OK && out[0] == LOOM_OK);
    assert(loom_control_take(&c, 101, &job));
    assert(loom_control_finish(&c, job.id, LOOM_OK) == LOOM_OK);
    assert(call(LOOM_RPC_RESULT, p, 4, out, 20, &size) == ESP_OK && out[1] == LOOM_JOB_SUCCEEDED);
    assert(call(LOOM_RPC_STATUS, NULL, 0, out, 20, &size) == ESP_OK && size == 20);
    assert(out[2] == 1 && out[3] == 0 && out[4] == 0 && out[8] == (LOOM_CAP_DISPLAY | LOOM_CAP_TOUCH));
    assert(call(LOOM_RPC_START, NULL, 0, out, 20, &size) == ESP_OK && out[0] == LOOM_DUPLICATE);
}
static void rpc_malformed(void)
{
    uint8_t out[20], p[32] = {0}; size_t size; reset(15);
    for (unsigned method = 1; method <= 5; ++method) {
        for (unsigned n = 0; n <= sizeof(p); ++n) {
            if ((method <= 2 && n == 0) || (method == 3 && n == 2) || (method == 4 && n == 4)) continue;
            assert(call(method, p, n, out, 20, &size) == ESP_OK && out[0] == LOOM_INVALID);
            assert(!c.start_attempted);
        }
    }
    assert(call(1, NULL, 1, out, 20, &size) == ESP_ERR_INVALID_ARG && size == 0);
    assert(call(1, NULL, 0, out, 19, &size) == ESP_ERR_INVALID_SIZE && size == 0);
}
static void rpc_has_no_side_effect_on_reject(void)
{
    uint8_t out[20], p[] = {0xff, 0xff}; size_t size;
    submitted(); assert(loom_control_verify_runtime(&c) == LOOM_OK);
    loom_control_t before = c;
    assert(call(3, p, 2, out, 20, &size) == ESP_OK && out[0] == LOOM_INVALID);
    assert(memcmp(&c, &before, sizeof(c)) == 0);
}
#define RUN(name) do { name(); puts("PASS " #name); ++count; } while (0)
int main(void)
{
    unsigned count = 0;
    RUN(unsupported_caps); RUN(diagnostic_start_admission); RUN(queued_not_executed); RUN(duplicate_request);
    RUN(busy_queue); RUN(expired_consumes_attempt); RUN(failed_start_no_retry);
    RUN(submitted_not_verified); RUN(fixed_tests_only); RUN(input_validation);
    RUN(result_integrity); RUN(rpc_status); RUN(rpc_start_result); RUN(rpc_diagnostic_start_result);
    RUN(rpc_malformed); RUN(rpc_has_no_side_effect_on_reject);
    printf("%u behavioral scenarios passed; host fake providers, DEVICE0\n", count);
    return 0;
}
