#include "wiring.h"
#include "native.h"
#include "esp_random.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

/* Leaf serializer. No calls to LVGL, display service, scheduler, logging,
 * allocation, or device I/O from inside it. No release can be lost to a
 * zero-time mutex attempt or a full event queue. */
static portMUX_TYPE owner_lock = portMUX_INITIALIZER_UNLOCKED;
static loom431_trial_t trial;
static uint64_t boot;
static TaskHandle_t worker;
static const void *loaded_vm;

bool loom432_boot_init(void)
{
    uint64_t fresh = 0;
    esp_fill_random(&fresh, sizeof(fresh));
    portENTER_CRITICAL(&owner_lock);
    const bool ok = !boot && fresh;
    if (ok) boot = fresh;
    portEXIT_CRITICAL(&owner_lock);
    return ok;
}

static bool own_job(loom431_job_t job)
{
    return job.generation && job.slot && trial.job.slot == job.slot &&
           trial.job.generation == job.generation;
}

bool loom432_reserve(loom431_job_t job)
{
    portENTER_CRITICAL(&owner_lock);
    const bool ok = loom431_expect(&trial, boot, job);
    portEXIT_CRITICAL(&owner_lock);
    return ok;
}

void loom432_worker_enter(loom431_job_t job)
{
    TaskHandle_t self = xTaskGetCurrentTaskHandle();
    portENTER_CRITICAL(&owner_lock);
    if (!worker && own_job(job) && trial.stage == LOOM431_OPEN) worker = self;
    portEXIT_CRITICAL(&owner_lock);
}

void loom432_job_end(loom431_job_t job)
{
    if (!job.generation) return;
    portENTER_CRITICAL(&owner_lock);
    if (own_job(job)) {
        loom431_job_revoked(&trial, job);
        worker = NULL;
        loaded_vm = NULL;
    }
    portEXIT_CRITICAL(&owner_lock);
}

void loom432_loaded(const void *vm, bool fixed_rom_file)
{
    TaskHandle_t self = xTaskGetCurrentTaskHandle();
    portENTER_CRITICAL(&owner_lock);
    if (worker && self == worker && loom431_loaded(&trial, trial.job, vm, fixed_rom_file))
        loaded_vm = vm;
    portEXIT_CRITICAL(&owner_lock);
}

void loom432_leaving(const void *vm)
{
    TaskHandle_t self = xTaskGetCurrentTaskHandle();
    portENTER_CRITICAL(&owner_lock);
    if (worker && self == worker && vm && vm == loaded_vm) {
        loom431_job_revoked(&trial, trial.job);
        worker = NULL;
        loaded_vm = NULL;
    }
    portEXIT_CRITICAL(&owner_lock);
}

bool loom432_render(loom418_owner_t owner, uint64_t now)
{
    portENTER_CRITICAL(&owner_lock);
    const bool ok = now <= UINT64_MAX - 120000 &&
                    loom431_renderable(&trial, trial.job, owner, now, now + 120000);
    portEXIT_CRITICAL(&owner_lock);
    return ok;
}

loom431_stage_t loom432_status(void)
{
    portENTER_CRITICAL(&owner_lock);
    const loom431_stage_t stage = loom431_observe(&trial);
    portEXIT_CRITICAL(&owner_lock);
    return stage;
}

uint32_t loom432_click(loom418_owner_t owner, const void *source)
{
    portENTER_CRITICAL(&owner_lock);
    const uint32_t ticket = loom431_touch(&trial, owner, source, true, true);
    portEXIT_CRITICAL(&owner_lock);
    return ticket;
}

bool loom432_callback(loom418_owner_t owner, uint32_t ticket, bool success)
{
    TaskHandle_t self = xTaskGetCurrentTaskHandle();
    portENTER_CRITICAL(&owner_lock);
    const bool dispatched = (self == worker || !success) &&
                            loom431_callback_done(&trial, trial.job, owner, ticket, success);
    portEXIT_CRITICAL(&owner_lock);
    return dispatched;
}

void loom432_lease_end(const void *session, uint32_t generation)
{
    portENTER_CRITICAL(&owner_lock);
    loom431_lease_revoked(&trial, session, generation);
    portEXIT_CRITICAL(&owner_lock);
}

uint64_t loom416_native_begin(loom416_owner_t owner)
{
    portENTER_CRITICAL(&owner_lock);
    const uint64_t epoch = loom431_frame_begin(&trial, owner);
    portEXIT_CRITICAL(&owner_lock);
    return epoch;
}

uint64_t loom416_native_rendering(loom416_owner_t owner)
{
    portENTER_CRITICAL(&owner_lock);
    const uint64_t epoch = loom416_rendering(&trial.frame, owner);
    portEXIT_CRITICAL(&owner_lock);
    return epoch;
}

void loom416_native_finish(uint64_t epoch, uint64_t ticket)
{
    portENTER_CRITICAL(&owner_lock);
    if (epoch && trial.frame.epoch == epoch && trial.frame.phase == LOOM416_RENDERING) {
        /* The pinned TE presenter supplies a ticket only after verifying
         * exact submitted/completed IDs and a healthy transfer. */
        if (ticket) (void)loom416_finish(&trial.frame, epoch, ticket);
        else loom431_abort(&trial);
    }
    portEXIT_CRITICAL(&owner_lock);
}

void loom432_frame_fault(uint64_t epoch)
{
    loom416_native_finish(epoch, 0);
}
