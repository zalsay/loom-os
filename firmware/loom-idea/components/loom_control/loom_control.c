#include "loom_control.h"
#include <limits.h>
#include <string.h>

void loom_control_init(loom_control_t *c, uint32_t caps)
{
    memset(c, 0, sizeof(*c));
    c->capabilities = caps & LOOM_REQUIRED_CAPS;
}

void loom_control_set_diagnostic_start(loom_control_t *c, bool allowed)
{
    if (c) c->diagnostic_start_allowed = allowed &&
        c->capabilities == (LOOM_CAP_DISPLAY | LOOM_CAP_TOUCH);
}

int loom_control_submit(loom_control_t *c, uint32_t request, uint16_t op,
                        uint16_t test, uint64_t now, uint32_t deadline, uint32_t *id)
{
    if (!c || !id || !request || !deadline || deadline > 10000 ||
        UINT64_MAX - now < deadline ||
        (op != LOOM_OP_START && op != LOOM_OP_TEST) ||
        (op == LOOM_OP_START && test != 0) ||
        (op == LOOM_OP_TEST && test != LOOM_TEST_LUA_SMOKE &&
         test != LOOM_TEST_UI_TOUCH_READY)) return LOOM_INVALID;
    if (c->job.state != LOOM_JOB_NONE && c->job.request_id == request) {
        if (c->job.operation != op || c->job.test_id != test) return LOOM_INVALID;
        *id = c->job.id;
        return LOOM_DUPLICATE;
    }
    if (c->job.state == LOOM_JOB_QUEUED || c->job.state == LOOM_JOB_RUNNING)
        return LOOM_BUSY;
    if (op == LOOM_OP_START) {
        if (c->start_attempted) return LOOM_NOT_READY;
        if (c->capabilities != LOOM_REQUIRED_CAPS && !c->diagnostic_start_allowed)
            return LOOM_UNSUPPORTED;
    } else if (c->capabilities != LOOM_REQUIRED_CAPS) {
        return LOOM_UNSUPPORTED;
    }
    if (op == LOOM_OP_TEST && !c->runtime_verified) return LOOM_NOT_READY;
    if (c->sequence == UINT32_MAX) return LOOM_FAILED;
    c->job = (loom_job_t){.id = ++c->sequence, .request_id = request,
        .expires_ms = now + deadline, .operation = op, .test_id = test,
        .state = LOOM_JOB_QUEUED, .result = LOOM_OK};
    /* Consume before dispatch, including ambiguous or failed starts. */
    if (op == LOOM_OP_START) c->start_attempted = true;
    *id = c->job.id;
    return LOOM_OK;
}

bool loom_control_take(loom_control_t *c, uint64_t now, loom_job_t *job)
{
    if (!c || !job || c->job.state != LOOM_JOB_QUEUED) return false;
    if (now >= c->job.expires_ms) {
        c->job.state = LOOM_JOB_FAILED;
        c->job.result = LOOM_EXPIRED;
        return false;
    }
    c->job.state = LOOM_JOB_RUNNING;
    *job = c->job;
    return true;
}

int loom_control_finish(loom_control_t *c, uint32_t id, int result)
{
    if (!c || c->job.id != id || c->job.state != LOOM_JOB_RUNNING ||
        result < LOOM_OK || result > LOOM_FAILED) return LOOM_INVALID;
    c->job.result = (uint8_t)result;
    c->job.state = result == LOOM_OK ? LOOM_JOB_SUCCEEDED : LOOM_JOB_FAILED;
    if (c->job.operation == LOOM_OP_START && result == LOOM_OK &&
        c->capabilities == LOOM_REQUIRED_CAPS) c->submitted = true;
    return LOOM_OK;
}

int loom_control_verify_runtime(loom_control_t *c)
{
    if (!c || !c->submitted || c->capabilities != LOOM_REQUIRED_CAPS)
        return LOOM_NOT_READY;
    c->runtime_verified = true;
    return LOOM_OK;
}
