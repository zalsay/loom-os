#pragma once

#include "display_service.h"
#include "loom_diag_contract.h"

/* Internal display-owner interface. Neither Lua nor RPC supplies these
 * identities or the cleanup function. Start/finish run on the bound owner
 * task, and this candidate admits only one Launcher per boot. */
typedef struct {
    uint64_t job;
    const void *vm;
} loom_launcher_key_t;

/* Called synchronously with the resident session locked, after the runner
 * has returned and can no longer dispatch Lua callbacks. Success means the
 * adapter detached all Lua display resources/references, left the native
 * parking screen active, and did NOT release the resident session or VM. */
typedef esp_err_t (*loom_launcher_release_locked_fn)(
    loom_launcher_key_t key, display_service_session_handle_t borrowed,
    lv_obj_t *parking, void *ctx);

typedef struct {
    int result;
    bool cleanup_called;
    bool cleanup_complete;
    esp_err_t cleanup_error;
    loom_diag_status_t home;
} loom_launcher_exit_t;

int loom_display_launcher_begin(loom_launcher_key_t key,
    loom_launcher_release_locked_fn release, void *ctx,
    display_service_session_handle_t *borrowed);

/* An invalid/stale key does not consume the pending exit. Once the matching
 * exit enters, failure is terminal. Home success is a fresh full-frame
 * receipt, NOT permission to close the VM or a Runtime-ready signal. */
int loom_display_launcher_finish(loom_launcher_key_t key, uint32_t budget_ms,
                                  loom_launcher_exit_t *out);
