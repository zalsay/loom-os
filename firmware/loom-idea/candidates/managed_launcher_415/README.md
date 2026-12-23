# 415: Managed native Launcher, deliberately unarmed

This entry is used only by the separately linked 415 ELF. The normal
project, frozen SDK and recovery sources are not edited. No candidate BIN,
bundle or install is produced.

- Retain the stock Iris startup wrapper, boot probe, inventory, status and
  enter-Recovery handler. Register a separate explicit acceptance method, then
  start the stock recovery support before invoking the resident 405 Launcher.
  The 405 entry is renamed at compile time; its display and Lua owners are
  unchanged. Legacy Loom control RPCs are not advertised by this candidate.
- Link the 413 policy and give only its commit callback a task-bound,
  single-consumption permit for both the Iris platform hook and the SDK OTA
  validity marker. Stock recovery-metadata logic remains downstream. A denial
  is a hard error; it is not the special Iris “platform unsupported” result.
- The candidate accepts a boot/job/lease identity as a confirmation request,
  not as a proof source. Independent native producers are not connected;
  the gate is unarmed and every acceptance attempt must fail. The commit
  path's existence in the ELF is not proof of its dynamic behavior.

## Evidence to wire next

| Owner | Candidate integration clue | Still required |
| --- | --- | --- |
| Display | Presenter completion sequence is available, and DisplayService owns the active generation. | Correlate a completed transfer with the specific Launcher flush and a still-live generation, not a baseline frame or unrelated ISR. |
| Lua | The LVGL binding assigns the real Lua state owner after loading its root screen. cap_lua changes the job to RUNNING in the submission path. | Tie the worker's actual Launcher UI to the job and generation and invalidate before exit or loss; job status alone is too early. |
| Touch | The LVGL touch adapter has a read callback and sets the pointer pressed state. | Observe a physical input reaching the currently active Launcher handler; mere registered input or a cached sample is not dispatch. |

Preserve failure, timeout and ownership invalidation before enabling positive
acceptance. Verify callback ordering without blocking an ISR, and exercise
the true RPC/platform path under host fakes before any hardware proposal.
This ELF was not executed; hardware recovery and a matching original
restore image remain separate requirements.
