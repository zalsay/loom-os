#ifndef LOOM416_NATIVE_H
#define LOOM416_NATIVE_H

#include "receipt.h"
#include "esp_display_present.h"

uint64_t loom416_native_arm(loom416_owner_t);
uint64_t loom416_native_begin(loom416_owner_t);
uint64_t loom416_native_rendering(loom416_owner_t);
void loom416_native_finish(uint64_t epoch, uint64_t ticket);
uint64_t loom416_native_take(loom416_owner_t, uint64_t epoch);
bool loom416_native_pending(uint64_t epoch);
void loom416_native_cancel(uint64_t epoch);
void loom416_native_drop(const void *session);
void loom416_native_end(const void *session);

/* In the display-service TU only. Call under the adapter lock; it
 * try-locks the handoff mutex, never waits in the reverse lock order. */
uint64_t loom416_active_witness(const void *session, const void *display,
                                const void *root, uint64_t epoch);

esp_err_t loom416_commit_observed(esp_display_presenter_t *,
                                  const esp_display_presenter_submit_t *, uint64_t *);

struct lua_State;
uint64_t loom416_launcher_witness(struct lua_State *);

#endif
