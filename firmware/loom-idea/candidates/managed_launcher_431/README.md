# IDEA 431 — native health adapter, host only

The adapter owns one trial's Lua proof and first-frame ledger. It adds trusted
scheduler identity, makes display diagnostics read-only, and separates queueing,
claiming and reporting a **simulated** outcome. It does not change 416/418/429
or any linked firmware.

## Native integration points, not installed

- The boot manager must initialize a fresh nonzero boot ID once per boot.
  The frozen Launcher entry currently has no such provider; the host supplies
  a fixture, and the eventual provider's lifetime still needs verification.
- In the frozen `cap_lua_async.c`, the scheduler initializes `s_jobs[slot]`,
  stores `ctx->slot`, releases `s_job_lock`, then creates the worker.
  A future native reservation must bind the chosen slot and a non-reused
  generation before that release, only for the privileged embedded Launcher
  submission. Carry both in the worker context to the fixed ROM file load.
  Neither a returned response string, public job ID, nor path by itself
  authorizes a bind; slot reuse must advance the generation (refuse wrap).
  Stop, failure to spawn, terminal transition and submission abort need
  publication in the same owner order before the old identity can be reused.
- Renderability must bind the running VM, root, session, display, pointer
  input and lease generation before arming the frame. Exact presenter
  completion and the actual callback return advance the ledgers. Wire lease
  revoke/close and presenter faults into the owner ordering, not only log
  messages. At confirmation and worker claim pass a *current* native snapshot
  including proof that stop/close/fault has not intervened. A fetch under one
  lock followed by a check under another is not sufficient.
- Replace the existing 416 stage-0 `loom416_launcher_witness` consumption
  and its timeout cancellation when wiring this candidate. Use
  `loom431_observe` under the owner serializer, then format the result
  outside it. Only explicit confirmation calls the receiver that takes the
  receipt; neither legacy diagnostic arming, taking nor cancellation can
  coexist with the new owner ledger.

## Ordering and limits

All adapter calls, including reads, belong to one serialized owner domain.
`confirm` only queues; `claim` rechecks the owner and deadline and grants one
simulation. Revoke before claim cancels it. Revoke after claim does not pretend
to undo an in-flight simulation; completion can be recorded but not advertised
as acceptance of the revoked job. An uncertain failure never retries. No I/O
callback is called inside the serializer. Host tests include two workers trying
to claim through the same mutex.

This is not a firmware lock-order proof. A scratch target overlay still needs
to prove the real producer-to-owner ordering, inability to drop revocations,
and cleanup without lock inversion. No OTA / NVS function may be substituted
for the simulation, including outside the mutex, until the actual claim/commit
and revocation semantics are reviewed. The installed firmware, device-specific
backup/restore and trust policy are not verified.
