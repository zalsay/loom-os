# Display session adapter candidate

`loom_display` calls the real display_service API, `xTaskGetCurrentTaskHandle()`
and `esp_timer_get_time()`. It is wired into the separate display build profile
through `loom_platform_display.c`, after the BSP bridge, Board Manager and
presenter-baseline path. The default root profile remains probe-only. No Lua
execution, writable storage, RPC job, task creation, touch synthesis, reset or
arbitrary callback is exposed by this adapter.

First valid init claims one process-lifetime singleton for the current task via
an atomic compare/exchange. Non-owner calls are rejected; an atomic try-entry
guard rejects reentrancy. No waiting/admission mutex is held across callbacks.
Task handles may be recycled: the owner task must outlive the adapter, must not
be deleted/replaced, and must not call from an ISR. This is not authentication or
a verified scheduler/concurrency guarantee. The existing LVGL render task and
producer/session lease remain upstream-owned; the bound caller is not that task.

With an existing baseline, one exclusive LVGL session may be opened. Fixed info
and touch-registration checks publish only DISPLAY|TOUCH, never STORAGE/LUA.
The sole UI_TOUCH_READY probe checks locked display geometry and a bounded touch
snapshot. Registration, geometry and a snapshot are API observations, NOT a
rendered Launcher frame, physical touch, automated UI execution or Runtime proof.

Budget is 1..10000ms. Real microsecond clock rollback (including within one ms)
or negative values poison the adapter. Policy rejects deadline equality and late
receipts; checkpoints prevent subsequent backend work. Successful lock receipts
are paired with unlock even if late. Upstream 1s/5s waits and callbacks cannot be
forcibly interrupted by this synchronous adapter. A stuck backend can block its
owner; no independent runtime supervisor or hard wall-clock bound is implemented.

Open errors are uncertain, even with NULL: upstream drops a possible slot-free
failure. The adapter quarantines permanently, preserves diagnostics and any
uncertain handle, and does not close unproven ownership or automatically retry.
Explicit close is attempted once only for an acquired session. Failure retains
the handle. Success retires it but still returns NOT_READY and quarantines: the
frozen upstream teardown ignores some unregister/deinit errors. No successful
owner cleanup/quiesced receipt is fabricated. `service_close_ok` is separate from
`resources_released_verified` (always false) and the original init/probe result.
No session operation attempted (missing baseline) is the only clean-close case.
There is no rebind/reinit after an attempt or quarantine.

Run `python -B tools/verify_display.py --output <fresh-report.json>` once. It
reserves the report before work, compiles actual adapter/owner C with ASan/UBSan,
the frozen real display_service.h and minimal *leaf* type/API shims. Each fake
scenario runs in a separate process, not through a production reset hook. It
also compiles the adapter translation unit using the real 343 SDK compile
context into a new evidence object, without modifying that frozen stage. The
2026-11-30 report includes the `diagnostic_screen` scenario and 35 passing
scenarios. Reports bind the headers/command/config; this is NOT an RTOS
execution, deployed backend test, hardware cleanup or Runtime acceptance.

The fresh IDF display profile stage 480 compiled the real application and
partition table once. It did not flash, reset, install or contact a device; the
stage is a compile milestone only. Stage 480 also links the one-shot
`loom_storage` owner, which reuses the Board Manager's initialized `nand_flash`
handle and registers DATA/SYSTEM logical roots. The diagnostic screen and this
storage receipt are not the Loom Launcher. `cap_lua`, the fixed bootstrap,
Launcher and the `runtime_verified` receipt remain absent, so Runtime/deployment
readiness stays false.
