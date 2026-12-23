# Synchronous notify and pre-close ownership (361, isolated)

`sx_notify` keeps the stack-shaped synchronous callback found in build 343.
RAW task startup and LVGL registration are the intended attachment sites for
an immutable activation token. The test supplies that value explicitly as
the producer would; no actual task, ISR or LVGL callback is modified. Forward
start's initial zero snapshot and later empty/error snapshots use the same
token as normal samples. A delayed old token is rejected after slot reuse.
Reservation is under the observer admission mutex; callback invocation is
outside it. If isolation wins in between, the blocked reservation is canceled.

The pre-close candidate consumes a single same-job/same-activation external
receipt covering producer stop, **outer** callback return and detach fencing,
in addition to a timely observer drain. It cannot validate the truth of those
three assertions; the harness supplies trusted fixture evidence. No partial
flags are accumulated. An observer return is not a producer join; an IRQ
sequence value is not proof of detach. The drain deadline is distinct from
cleanup timeout, which is not implemented here.

The owner disarms new hardware acquisition and the Lua hook, then executes
a result-bearing cleanup once. On error, VM, execution context, job and
output remain owned, no close or completion callback runs, and replacement
does not bind. On success, synchronous close completes before job completion.
The observer context must have stable storage outside the Lua VM and stay
alive through finalizers. Owner calls are serialized, cannot yield control to
another lifecycle owner and must return normally. A quarantined capsule cannot
unwind the original caller and leave behind dangling references. No recovery
or forced teardown is implemented.

343 currently uses void exit hooks and calls `lua_close` before returning.
Its async caller subsequently publishes terminal status and frees output,
arguments and job context. The execution context also borrows stop and log
references. A production change must retain all of these (and task/owner tag,
until a new owner really exists); a branch skipping `lua_close` alone is not
sufficient. The pinned original hook loop and the four-line close boundary
are executed in a host negative control with an instrumented fake Lua VM.
Everything else from 343 is read-only. No SDK, FreeRTOS, real Lua, LVGL,
actual detachment or device has been exercised by this fixture.
