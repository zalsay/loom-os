# Touch observer detach candidate (359, not linked)

Only the touch observer contract from 358 is in scope. Install returns a nonzero
generation. A producer binds its original generation **before deferred work**
and reserves a ticket under the same mutex that closes admissions. Moving a
ticket from reserved to running is also under that mutex. Only the unique
invocation drops a running ticket, after the callback returns. The callback
does not run under the registry mutex. A queued item may be canceled only
before starting. A ticket is bound to registry object, generation, slot and
never-reused serial; it is not an authorization credential.

Detach only closes admissions. The lifecycle dispatcher polls `lo_reap` with
an external bounded deadline. `LO_PENDING` means the old context must stay
live; only a single successful reap of that generation permits release. There
is no blocking drain API to self-wait inside a callback. On timeout or another
definitive failure the dispatcher calls `lo_quarantine`. The first nonzero
error and the callback/context are retained, remaining not-yet-started
invocations are blocked, running invocations may return, and no successful
reap or reinstall is allowed, even after the counts reach zero. The lifecycle
dispatcher serializes decisions; a successful reap wins if already completed.
No automatic retry or recovery API is provided.

Caller obligations: stable, initially zero storage and a real acquire/release
mutex with infallible lock/unlock; never copy, reinitialize or free the registry
while calls or tickets may exist. Calls are task-context only, not ISR. The
lifecycle owner controls install/detach/reap/quarantine and context release.
Event payload and ticket routing remain the caller's responsibility. A callback
must return normally; task abort, cancellation or nonlocal exit do not imply
return. This model fails closed rather than evicting live tickets at its fixed
capacity of eight; queue sizing, backpressure and callback reentrancy policy
remain integration concerns.

Host checks use a pthread mutex and condition-variable schedules. They do not
test ESP-IDF/FreeRTOS, ISR, LVGL input unregister, worker/timer stop, the display
presenter, real VM shutdown, or production compatibility. Observer reap alone
is not a full 357 drain receipt.
