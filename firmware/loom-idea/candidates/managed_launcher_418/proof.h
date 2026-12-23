#pragma once
#include <stdbool.h>
#include <stdint.h>

/* Private, single managed Launcher trial per boot. Zero-initialize before use.
 * The native wrapper serializes all accesses; no operation reaches the gate. */
typedef struct {
    const void *vm, *session, *display, *root, *touch;
    uint32_t generation;
} loom418_owner_t;

enum loom418_stage {
    LOOM418_IDLE, LOOM418_EXPECTED, LOOM418_LOADED, LOOM418_RUNNING, LOOM418_ENDED
};

typedef struct {
    enum loom418_stage stage;
    const void *vm;
    loom418_owner_t owner;
    uint32_t next, pending;
    bool touch_dispatched;
} loom418_proof_t;

bool loom418_expect(loom418_proof_t *);
bool loom418_load(loom418_proof_t *, const void *vm, bool expected_file, bool async_job);
bool loom418_bind(loom418_proof_t *, loom418_owner_t);
bool loom418_running(const loom418_proof_t *, loom418_owner_t);
uint32_t loom418_enqueue(loom418_proof_t *, loom418_owner_t, const void *source,
                        bool click, bool owned_target);
bool loom418_dispatch(loom418_proof_t *, uint32_t, loom418_owner_t, bool callback_ok);
void loom418_end(loom418_proof_t *, const void *vm, const void *session, bool closing);
