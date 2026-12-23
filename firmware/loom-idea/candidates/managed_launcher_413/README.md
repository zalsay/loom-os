# 413: Managed native Launcher health contract

This is a standalone C candidate. It does not replace either `app_main`,
modify ESP-Iris or recovery, register RPCs, or select a firmware profile.
The healthy action in the host test is a counted fake, not an OTA call.

| Evidence required for the same boot, Lua job, and display lease | Does not count |
| --- | --- |
| Display owner confirms a completed Launcher-frame transfer on that lease | Baseline acknowledgement, paint scheduled, or `session.mark("launcher_tree")` |
| Native Lua worker confirms the current Launcher job is running with its UI bound | Async enqueue success or an arbitrary Lua marker |
| Native input owner confirms dispatch to that Launcher session | Touch controller detected, LVGL input registered, or a stale input event |

Completing the evidence does not auto-accept. Accept before the exclusive
deadline and only on an explicit, identity-bound request. A matched fault,
lease/job loss, expired deadline or reversed clock closes that boot's trial.
A successful duplicate for the same epoch acknowledges without writing again.
Failed commits are terminal: failure might follow a partial OTA write.

## Target integration to verify next

1. Retain the normal application's Iris boot probe, RPC/inventory registration
   and recovery start. Start Launcher display/touch/Lua as a separate
   supervised stage; do not make maintenance depend on a successful UI start.
2. Bind native receipt producers to their existing owner and lifetime. Use an
   exclusive owner/bridge to serialize acceptance with invalidation and verify
   the lease and job are still live at the write boundary. Fail closed for
   missing producer wiring; panel completion is not physical visibility.
3. Leave auto-accept disabled. The pinned stock no-payload confirm RPC calls
   `esp_iris_mark_healthy()`; any path that reaches
   `esp_iris_platform_mark_healthy()` could otherwise bypass the contract.
   Use a candidate-only guard at the common platform boundary, plus an
   explicit route bound to the current identity. Deny legacy acceptance in
   that profile unless it can enforce the same contract. Do not change
   status, inventory, or enter-recovery semantics. Denials must use a hard
   error, not `ESP_ERR_NOT_SUPPORTED`: Iris treats that value as a successful
   platform omission and publishes healthy.
4. Verify the exact linked entry and every caller of OTA validity marking in
   the actual S31 candidate, including legacy RPC and direct/native callers.
   Check both the OTA validity write and the subsequent recovery-metadata
   write. A failure of the second is not proof the first was undone. Do not
   claim restore readiness; a matching original image remains a separate gate.
