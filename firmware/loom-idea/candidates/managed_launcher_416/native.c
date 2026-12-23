#include "native.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static loom416_ledger_t s_ledger;
static portMUX_TYPE s_lock = portMUX_INITIALIZER_UNLOCKED;
static bool s_ended;

uint64_t loom416_native_arm(loom416_owner_t owner)
{
    portENTER_CRITICAL(&s_lock);
    const uint64_t result = !s_ended && !s_ledger.epoch ?
                            loom416_arm(&s_ledger, owner) : 0;
    portEXIT_CRITICAL(&s_lock);
    return result;
}

uint64_t loom416_native_begin(loom416_owner_t owner)
{
    portENTER_CRITICAL(&s_lock);
    const uint64_t result = loom416_begin(&s_ledger, owner);
    portEXIT_CRITICAL(&s_lock);
    return result;
}

uint64_t loom416_native_rendering(loom416_owner_t owner)
{
    portENTER_CRITICAL(&s_lock);
    const uint64_t result = loom416_rendering(&s_ledger, owner);
    portEXIT_CRITICAL(&s_lock);
    return result;
}

void loom416_native_finish(uint64_t epoch, uint64_t ticket)
{
    portENTER_CRITICAL(&s_lock);
    (void)loom416_finish(&s_ledger, epoch, ticket);
    portEXIT_CRITICAL(&s_lock);
}

uint64_t loom416_native_take(loom416_owner_t owner, uint64_t epoch)
{
    portENTER_CRITICAL(&s_lock);
    const uint64_t result = loom416_take(&s_ledger, owner, epoch);
    portEXIT_CRITICAL(&s_lock);
    return result;
}

bool loom416_native_pending(uint64_t epoch)
{
    portENTER_CRITICAL(&s_lock);
    const bool pending = s_ledger.epoch == epoch &&
                         (s_ledger.phase == LOOM416_ARMED ||
                          s_ledger.phase == LOOM416_RENDERING);
    portEXIT_CRITICAL(&s_lock);
    return pending;
}

void loom416_native_cancel(uint64_t epoch)
{
    portENTER_CRITICAL(&s_lock);
    loom416_cancel(&s_ledger, epoch);
    portEXIT_CRITICAL(&s_lock);
}

void loom416_native_drop(const void *session)
{
    portENTER_CRITICAL(&s_lock);
    loom416_drop(&s_ledger, session);
    portEXIT_CRITICAL(&s_lock);
}

void loom416_native_end(const void *session)
{
    portENTER_CRITICAL(&s_lock);
    /* One embedded Launcher trial per boot; an early exit also forbids arm. */
    s_ended = true;
    loom416_drop(&s_ledger, session);
    portEXIT_CRITICAL(&s_lock);
}
