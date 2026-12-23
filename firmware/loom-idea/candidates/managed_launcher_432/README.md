# 432 — isolated S31 wiring, object-only

The generator uses frozen sources and injects no changes into the production
tree. The private Launcher entry requests a boot-local, nonzero hardware
random value. This is correlation, not an authentication token or a proven
across-reboot uniqueness guarantee. The embedded submission is an explicit
native function, not reachable through the ordinary JSON scheduler request.
The scheduler writes a reserved slot and nonzero monotonic generation in the
worker context **before** handing off the slot lock and creating the task.
The generation is not parsed from a name, a path or the public job string.
Worker entry ties this reservation to the current FreeRTOS task and successful
fixed-ROM load ties it to the VM.

The single owner spinlock is a **leaf**: scheduler slot lock, display handoff
mutex and LVGL can call into it, but it takes none of them. Time, RNG, current
task lookup, logging, Lua work, and driver operations are outside that spinlock.
Stop invalidates before setting the poll flag; failed spawn, worker finish,
and pre-VM-close cleanup also invalidate. The lease handoff, close, exit and
fault paths publish with producer identity and generation. The adapter
reports observed task-context refresh/transfer failures. If the presenter
is faulted only in an ISR, it is not yet proven that an immediate wake and
revocation reach the owner. Don't wire any accept/claim path while that and
the atomic current-owner snapshot are unresolved.

Stage-0 arms the 431 ledger, then logs only an observed state. The old
blocking, consuming and timeout-cancelling logger is removed. The retained
TE presenter returns a positive ticket only when the exact submission and
completion are observed; the renderer bridge records that owned epoch.
The real pointer event and completed Lua callback feed the same trial.

No native object calls confirm, claims work, writes storage, or arms an OTA
health transition. The 429/431 pure state machines are compiled only as
dependencies for symbol analysis. A full firmware link, threaded runtime
test, immediate ISR fault delivery and hardware timing are separate gates.
