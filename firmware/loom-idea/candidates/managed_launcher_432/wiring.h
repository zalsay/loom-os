#ifndef LOOM432_WIRING_H
#define LOOM432_WIRING_H

#include "../managed_launcher_431/native_trial.h"
#include "esp_err.h"

bool loom432_boot_init(void);
esp_err_t loom432_submit_embedded(void);
bool loom432_reserve(loom431_job_t);
void loom432_worker_enter(loom431_job_t);
void loom432_job_end(loom431_job_t);
void loom432_loaded(const void *vm, bool fixed_rom_file);
void loom432_leaving(const void *vm);
bool loom432_render(loom418_owner_t, uint64_t now_ms);
loom431_stage_t loom432_status(void);
uint32_t loom432_click(loom418_owner_t, const void *source);
bool loom432_callback(loom418_owner_t, uint32_t ticket, bool success);
void loom432_lease_end(const void *session, uint32_t generation);
void loom432_frame_fault(uint64_t epoch);

#endif
