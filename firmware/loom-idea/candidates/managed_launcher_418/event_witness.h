#pragma once
#include "proof.h"
typedef struct lua_State lua_State;

bool loom418_trial_expected(void);
void loom418_trial_aborted(void);
void loom418_file_loaded(lua_State *, const char *path, const char *job_id);
void loom418_file_leaving(lua_State *);
void loom418_session_revoked(const void *, bool closing);

/* Service provides the live lease view. Lua/LVGL accesses are made with
 * the LVGL serialization already held; service takes handoff mutex for 0 ticks. */
bool loom418_live_lease(const void *session, const void *display,
                       uint32_t *generation, const void **touch);
void loom418_launcher_renderable(lua_State *);
uint32_t loom418_latch_locked(void *event, const void *target);
void loom418_callback_done(lua_State *, uint32_t, bool callback_ok);
void loom418_lvgl_events_reset_locked(void);
