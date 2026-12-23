# Owner lifecycle policy (host-only)

`loom_owner` is a pure C, serialized lifecycle policy core. It does not initialize
display/touch, invoke callbacks, create tasks, acquire locks, stop a backend,
execute Lua, or contact a device. The default `main/CMakeLists.txt` remains the
probe-only profile and uses `loom_platform_lua_probe.c`: at most LUA capability,
start/test unsupported and Runtime unverified. The separate display profile now
links `loom_owner` and the real `loom_display` adapter into
`loom_platform_display.c`; this is a host/build integration point, not a claim
that the default image or a device has initialized the owner.

Zero-initialize one object, bind a nonzero caller-supplied token once, then use
that same token for all transitions. This is an adapter contract, not a trusted
FreeRTOS task identity check or security boundary. Keep the object private and
serialize all access; the core is not thread-safe. Production integration must
obtain a real task identity and monotonic clock, and enforce exclusive ownership.

Legal flow: UNBOUND -> IDLE -> INITIALIZING -> READY -> PROBING -> READY.
An initialization/probe failure, deadline (including equality), or clock rollback
revokes capabilities and requires cleanup. A late receipt cannot undo this state.
Only one initialization and one fixed UI_TOUCH_READY probe may begin. Invalid
arguments do not consume an attempt; a begun operation consumes it before any
external work. Budgets are 1..10000 ms; deadline overflow is rejected.

Initialization accepts only the exact DISPLAY|TOUCH mask reported by a trusted
adapter. This receipt is not proof of working hardware. Lua/storage capabilities
are never published, and `loom_owner_runtime_verified()` always returns false.
There is no arbitrary script, path or successful Runtime setter.

READY or NEEDS_CLEANUP can enter CLEANING only with an explicit `quiesced=true`
adapter receipt. That Boolean does not implement cancellation: a future adapter
and independent supervisor must stop/join in-flight work, enforce cleanup time
limits, release locks/resources on their owning task, and only then report true.
The policy cannot terminate a stuck backend. Successful cleanup closes the object;
failure quarantines it without retry/rebind. `cleanup_result` is separate from the
original initialization/probe `result`. No automatic reset, retry or reinitialization.

Run `python -B tools/verify_owner.py --output <new-report.json>` once. It reserves
the report path before compiling the actual C policy and tests with clang,
ASan/UBSan, then records source hashes and each actual scenario. Host policy tests
do not validate real task scheduling, concurrency, display/touch, cleanup effects,
IDF linkage, installation, deployment or Runtime readiness. A fresh real adapter
integration and proportionate offline/device acceptance remain separate work.
The 2026-12-01 display/storage-owner build (stage 480) compiled the display
profile and partition table once; it recorded `capabilities=0`,
`runtime_ready=false`, `deployment_ready=false`, and no device requests. The
storage owner is wired for the next milestone but does not publish
`LOOM_CAP_STORAGE` until the SYSTEM image and fixed Runtime assets exist.
