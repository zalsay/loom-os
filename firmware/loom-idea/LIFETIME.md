# Lifetime/borrow contract and independent host model (352)

This is a proposed contract plus a host model in tests/, NOT a production
component or adapter. No CMake/main/provider/upstream callback is changed.
349 publication validate is a point observation, never an admission ticket.
348's callback/lease/quarantine race remains unfixed. This model does not wrap
publication reads in a lifecycle mutex or pretend owner.quiesced=true is a drain.

## Ownership and storage

One externally serialized, non-reentrant owner exclusively initializes and advances lifetime,
performs backend steps and reads non-atomic state/errors. Callbacks access only
the gate and immutable resource pointer through lm_visit. Publish the initialized
control block with external thread synchronization. Do not copy/rebind/reinit,
directly mutate it, or call APIs on uninitialized/unsupported storage.

The resource is owned by the owner, never by publication views. A successful
lm_visit CAS increments the count before accessing it. The supplied visitor must
return normally exactly once, cannot retain the pointer, cancel/longjmp/exit its
thread, call owner lifecycle APIs, or perform async work that outlives the visit.
Visitors sharing a resource still need their own data/renderer serialization;
this gate protects lifetime, NOT renderer thread-safety. No trusted task identity
or security boundary is provided. There is no raw acquire/release token to copy
or release twice. Rejected visits leave the caller's result unchanged.
Visitor arguments/results are caller-owned and live until the whole visit returns;
they must not alias reclaimed resource/private control storage or be concurrently
modified. Backend actions also must not reenter owner lifecycle operations.

Control block and callback context lifetime is LONGER than resource lifetime.
Count zero alone says nothing about delayed entrants not yet at the gate. Keep
both alive until callback producers are stopped/joined and detach's synchronous
fence proves no future/pending API entry. Even a rejected callback must have live
control storage. The model never frees that storage; harness threads join before
their stack storage is reclaimed. A late-entry test deliberately retains storage
after resource free and verifies rejection without a resource dereference.
In the late-entry/stress harness, fake detach only returns a simulated receipt;
it intentionally does NOT join the test API callers. Their stable storage is
retained and all threads later joined. This tests rejection, not a truthful
backend detach fence. DONE cannot authorize callback/control-context free.

## Event order and invariants

Admission and close share one seq_cst atomic word: sticky bit plus count (capacity
8 in this deliberately small model). CAS admission before close is counted;
admission after close is rejected. Count cannot wrap. Capacity rejects BUSY, not
an implicit close. Admission retry can contend; this is NOT wait-free/ISR timing
or a target lock-free-support claim. Init checks host atomic support.

Owner order: OPEN -> close RMW -> DRAINING -> count zero -> QUIESCE ->
DETACH_FENCE -> RESTORE -> DESTROY -> DONE. advance makes one backend call per
successful step, never calls a backend while counted visitors exist, never waits
with a callback mutex, and rejects before close. During draining, CLOSED blocks
new resource access; existing visitors continue safely and return their count.
An output/result write after the decrement may still be in flight: only resource
use is drained. External join/fence remains required to reclaim callback context.

QUIESCE success must mean renderer/device work has stopped without freeing
borrowed storage. DETACH_FENCE success must mean callbacks are unregistered AND
all dispatcher/ISR/task pending entries have synchronized; mere unregister return
is insufficient. RESTORE success restores previous owner state without reopening
this gate. DESTROY alone may free the resource. Model hooks only simulate those
receipts; they do not establish that any real backend meets them. Backend calls
may block: target owner task, cancellation/time budgets and safe failure handling
need independent implementation. No model supervisor can stop a stuck device.

begin_close records the supplied original operation result once (zero is normal
close). Repeated close cannot overwrite it. A failing backend records separate
cleanup_error and failing next_step, enters permanent QUARANTINED, never retries
or invokes later steps, and never reopens. Failure may have partial effects: keep
storage/resources quarantined and do not claim release or blindly retry/free.
The test harness frees its fake retained allocation only after no producers exist;
this is harness disposal, NOT a lifecycle cleanup retry.

Publication integration remains future work: fail closed admission first, then
publish HANDOFF/terminal diagnostics with complete error provenance. BUSY or a
snapshot/terminal receipt is never a cleanup authorization. This model is not an
atomic close-plus-publication transaction; no terminal snapshot implies release.

## Validation boundary

verify_lifetime_model.py reserves a fresh report/trace, compiles actual model C
and test C twice, and runs each of 12 scenarios once per ASan/UBSan and TSan
(24 scenario executions, 2 host compiles, 26 receipts if all pass). No SDK import,
prepare/build/link/package, device, reset, upload, install or deploy. First failure
is retained, not retried. Each run asserts exact PASS output plus C assertions.

Scenarios: invalid inputs; full ordered cleanup; delayed entry after resource
destroy; counted visitor held across close/drain; eight counted visitors and
capacity rejection; sticky close/first operation error; visitor error returning
its count; independent quiesce/detach/restore/destroy failures with no later step
or retry; four-thread unhooked 40000-attempt close stress (including rejection).
Controlled cases pause inside the visitor or before entry, not at arbitrary CAS
instructions. Condition gates have five-second deadlines; processes have separate
timeouts. Test mutexes perturb scheduling and add happens-before edges. Stress
does not guarantee a particular overlap or exhaust schedules. Passing cannot
prove RTOS scheduling, hardware drain/fence, real resource release, adapter race
repair, target compilation, full firmware, deployment or Runtime readiness.
