# Exit handoff candidate (357; not linked)

This standalone C state machine distinguishes execution stopped, drain accepted,
cleanup in progress, resources released, and quarantine. A one-shot VM close
permission comes only after accepted drain and successful cleanup. The original
execution result and the drain/cleanup error occupy different fields.

The caller supplies stable, zero-initialized storage once, a unique nonzero
owner/generation/request tuple, and a single serialized dispatcher. The storage
is private to the dispatcher and may not be copied, cleared, reused, concurrently
accessed, or freed in a callback. Keys match delayed/duplicate notifications; they
are not authorization credentials. Lifetime of the dispatcher/control block and
uniqueness of generations must be guaranteed outside this candidate.

Use one definitive drain receipt confirming outer callbacks returned, producers
stopped, and detach synchronized delayed entry. Partial observations are neither
accumulated nor proof of drain. The candidate does not itself stop tasks, fence
interrupts or verify backend assertions. An error after an accepted definitive
receipt would be a caller contract violation, not a second event to merge.

The cleanup callback executes once, in the owner context while the VM is alive.
It must return normally and may use read-only inspection; mutations during it are
busy. Zero is a trusted guarantee that all relevant references and resources are
released, not just paused, stopped, or queued. Any drain/cleanup error quarantines
the object with the first error; retained or partially cleaned backend resources
must not be reused, retried, or forcibly freed. The candidate does not reclaim them.

Acquiring close permission does not invoke or confirm lua_close, task join, or
final reply publication. The real ESP-Claw/LVGL adapters, their drain and lifetime
proof, and their error-return paths are not wired. No SDK/device validation.
