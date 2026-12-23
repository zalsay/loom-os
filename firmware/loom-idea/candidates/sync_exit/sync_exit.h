#ifndef LOOM_CANDIDATE_SYNC_EXIT_H
#define LOOM_CANDIDATE_SYNC_EXIT_H

#include "../touch_binding/binding.h"

typedef enum { SX_RAW=1, SX_LVGL } sx_path;
typedef struct { tb_source source; sx_path path; } sx_activation;

/* Activation is copied into the particular task or LVGL registration before
 * any wake/read. It does not point at a mutable session slot. */
lo_status sx_notify(sx_activation activation, const tb_snapshot *snapshot);

enum { SX_PRODUCERS_STOPPED=1, SX_OUTER_RETURNED=2, SX_DETACH_FENCED=4, SX_EXTERNAL_ALL=7 };
typedef struct { lh_key key; uint64_t activation; unsigned flags; } sx_proof;
typedef enum { SX_NEW=0, SX_RUNNING, SX_WAITING, SX_CLOSED, SX_QUARANTINED } sx_phase;
typedef enum { SX_OK=0, SX_INVALID, SX_STALE, SX_WAIT, SX_BUSY, SX_BLOCKED, SX_INVARIANT } sx_status;

/* The owning task/capsule must keep each referenced object live. On blocked
 * exit it must not return through an unconditional free/destruction path. */
typedef struct { void *vm, *exec, *job, *output; } sx_capsule;
typedef struct {
    void (*disarm)(void *vm); /* revoke new hardware acquisitions and execution hook */
    int (*cleanup)(sx_capsule live); /* first nonzero error; no retry */
    void (*close)(void *vm); /* synchronous, once, returns normally */
    void (*complete)(sx_capsule closed, int execution_result); /* release/publish, no VM use */
} sx_ops;

/* Zeroed stable job storage, serialized by its lifecycle owner. No concurrent
 * inspection; only the copied activation is shared with producers. Keep the
 * observer context outside VM-owned memory and live through close and complete. */
typedef struct {
    lh_handoff handoff;
    lh_key key;
    tb_binding *binding;
    sx_capsule live;
    sx_ops ops;
    tb_source source;
    sx_phase phase;
    bool in_call;
    uint64_t last_now;
} sx_exit;

sx_status sx_bind(sx_exit *x, tb_binding *binding, lh_key key, sx_capsule live,
                  sx_ops ops, lo_callback notify, void *touch_context);
sx_status sx_source(const sx_exit *x, sx_path path, sx_activation *out);
sx_status sx_stop(sx_exit *x, lh_key key, int execution_result, uint64_t deadline);
/* External proof is trusted and must cover the entire old activation at once.
 * A NULL/partial proof polls only; the function never combines partial flags. */
sx_status sx_advance(sx_exit *x, lh_key key, const sx_proof *external);

#endif
