# Producer/exit binding candidate (360, not linked)

This host-only adapter exercises the unchanged 359 observer and 357 exit
handoff together. Its copied `tb_source` belongs to a specific producer
incarnation, not the current observer. Bind at activation before publishing
that source to the RAW task or LVGL callback registration. Pass it through
deferred work, including zero-point/error/stop snapshots. Copy the snapshot,
reserve against the original generation, then enqueue a value item. Rejecting
the enqueue cancels the reservation; the queue must guarantee no visibility
when it returns false. On successful enqueue a consumer either invokes that
item or explicitly drops it; no eviction without canceling the ticket.

Binding audit against the frozen display-build-343 sources:

- Both `display_service_lvgl_touch_read` and `display_service_raw_touch_task`
  reach `display_service_notify_touch_internal`; the forward-start path
  emits an initial zero snapshot there too. Production has no observer queue in
  this path: notify stores the snapshot and invokes a copied callback/context
  outside the lock. Do not introduce an asynchronous queue into production
  simply to match this fixture. Even for synchronous delivery, the activation
  token and reservation must be in place before crossing the existing
  unlocked-call boundary. The ISR only wakes the producer.
- A production binding must store a stable per-activation token before
  RAW/LVGL work can be scheduled. Do not read a mutable "current generation"
  while publishing old IRQ work, or refer to a session slot after reuse. Route
  stop/reset snapshots with the outgoing token. Validate actual producer
  lifetime and ISR fencing in a separate integration step.
- In the real exit path `cap_lua_runtime_execute_file` runs void cleanup
  hooks immediately before `lua_close`; the outer `cap_lua_job_task` reports
  termination after it returns. Neither is presently a dispatcher that
  retains VM ownership on observer timeout. The candidate models the required
  owner at that pre-close boundary; it does not claim the current flow is fixed.

Lifecycle calls are serialized by one owner. It binds a unique, non-recycled
handoff (owner, generation, request) tuple and retains the old context. It
records execution stopped separately, then closes admission. Poll checks a
single immutable absolute deadline from a nondecreasing clock, both before
and after registry reap. At or beyond that deadline, including a clock step
across reap, context is not released; the owner latches the error, quarantines
the handoff, and blocks rebind. The registry may already be empty in the
crossing case. The clock callback, registry mutex, and context/storage lifetimes
must be valid throughout. These checks do not preempt a blocked mutex or prove
the production RTOS can meet the deadline.

Only successful in-time reap permits one observer-context return. A shared
context still needs every other lifecycle fence before final release. Observer
success does not advance the exit handoff's full-drain state and cannot issue
VM close permission. Timeout reports only a drain error, preserving the
independently recorded execution result. A single owner must coordinate the
other paths; no one may send full success upstream while this binding is pending.

The harness uses a fake fixed-size queue and fake time plus real pthread
interlocks; it does not execute production sources, LVGL, FreeRTOS, VM cleanup,
or device code. Candidates are unlinked. Source inspection cannot prove
hardware drain, deadline enforcement, or deployment readiness.
