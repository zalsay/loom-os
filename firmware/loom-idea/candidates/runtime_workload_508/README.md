# IDEA 508 — fixed Loom Runtime workload

507's Local Demo is a navigation placeholder. It mounts the Launcher but
never loads a Loom service or timer. 508 derives from the sealed 507 sources.
Local Demo now uses the actual frozen service runner, resource registry and
App timer API. The admitted Launcher owner runs the workload once per open:
start one service, fire one timer, stop the service, then prove the pending
timer was cancelled and the registry is inactive. The clock is virtual and
deterministic. It does not measure board timing.

The screen shows `Runtime PASS` or `Runtime FAIL`. An existing USB `OPEN_DEMO`
reports `APPLIED` only if the workload passes; otherwise it reports
`ACTION_FAILED` at Demo, where Back still works. This is a Runtime receipt,
not a panel/frame receipt. Physical taps don't mint USB tickets. Startup,
Exit to IDEA Home, reopen, transport, and the schema-1 message format are
unchanged. No automatic execution on boot, new RPC, user-supplied script,
network listener, or storage write is introduced.

From the repository root: `python3 -B firmware/loom-idea/candidates/runtime_workload_508/verify.py link`.
The host tests the generated entry, actual Lua modules and USB control logic
through simulated widgets. The S31 ELF is temporary; no image is packaged or
installed. On-device Runtime execution and timing, general remote debugging,
and full Loom OS startup are outside this check.
