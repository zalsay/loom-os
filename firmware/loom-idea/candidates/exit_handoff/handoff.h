#ifndef LOOM_CANDIDATE_EXIT_HANDOFF_H
#define LOOM_CANDIDATE_EXIT_HANDOFF_H

#include <stdbool.h>
#include <stdint.h>

typedef struct {
    uint64_t owner;
    uint64_t generation;
    uint64_t request;
} lh_key;

typedef enum {
    LH_OK, LH_INVALID, LH_STALE, LH_PENDING, LH_BUSY, LH_ALREADY, LH_BLOCKED
} lh_result;

typedef enum {
    LH_NEW, LH_RUNNING, LH_WAIT_DRAIN, LH_DRAINED, LH_CLEANING, LH_RELEASED, LH_QUARANTINED
} lh_phase;

typedef enum {
    LH_FAILED_NONE, LH_FAILED_DRAIN, LH_FAILED_CLEANUP
} lh_failure;

enum {
    LH_CALLBACKS_RETURNED = 1u << 0,
    LH_PRODUCERS_STOPPED = 1u << 1,
    LH_DETACH_FENCED = 1u << 2,
    LH_FULL_DRAIN = LH_CALLBACKS_RETURNED | LH_PRODUCERS_STOPPED | LH_DETACH_FENCED
};

typedef struct {
    lh_phase phase;
    bool execution_stopped;
    bool resources_released;
    bool vm_close_claimed;
    int execution_result;
    lh_failure failure_stage;
    int handoff_error;
} lh_view;

/* Stable, zero-initialized once. Private fields; all calls externally serialized. */
typedef struct {
    lh_key key;
    lh_phase phase;
    lh_failure failure_stage;
    int execution_result;
    int handoff_error;
    bool vm_close_claimed;
} lh_handoff;

/* Called synchronously once, while the VM is alive. Zero means fully released. */
typedef int (*lh_cleanup_fn)(void *arg);

lh_result lh_init(lh_handoff *handoff, lh_key key);
lh_result lh_note_stopped(lh_handoff *handoff, lh_key key, int execution_result);
/* A trusted owner supplies one final drain receipt; partial flags are never accumulated. */
lh_result lh_note_drain(lh_handoff *handoff, lh_key key, unsigned evidence, int drain_error);
lh_result lh_run_cleanup(lh_handoff *handoff, lh_key key, lh_cleanup_fn cleanup, void *arg);
/* A one-time permission, not a report that lua_close happened or a task joined. */
lh_result lh_take_vm_close(lh_handoff *handoff, lh_key key);
lh_result lh_read(const lh_handoff *handoff, lh_key key, lh_view *out);

#endif
