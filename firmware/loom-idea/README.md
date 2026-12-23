# Loom Runtime as an ESP-Mosaico IDEA

本工程的构建、安装和真机验收目标见 [IDEA App 目标文档](IDEA-APP-TARGET.md)。

The current offline candidate is [IDEA 517](candidates/resident_runtime_517/README.md).
It runs the SYSTEM main.lua in the 512 resident owner, using the 515 searcher
(originally exercised in the 499 fixture). The 516 compilation checks and 517
host lifecycle replay use working-tree assets validated by pack_runtime.
The ESP32-S31 application ELF linked with all 70 current sources (314,987 bytes,
pin `0044a9e936be77e4025303b30ff41a335f095e94be4101ec8d5a728c5d443db6`).
No device installation or hardware acceptance is claimed.
This is an Espressif native IDEA application, not JetBrains IntelliJ IDEA.

## Architecture and current boundary

The native application uses the official retained Vibe Mode application layout,
ESP-Iris USB diagnostics and recovery adapter. A bounded Loom RPC service queues
work for the application owner task; it never enters Lua/LVGL from Iris's worker.
The pure C control core has no dynamic allocation. One active job and one retained
result are supported. It is not a durable multi-client queue.

The selected `loom_platform_lua_probe.c` runs isolated engine and core smoke
probes in `app_main`. Both succeeding reports **Lua only** (mask 2); failure
reports zero.
An additional owner-task-only probe now loads the exact existing `core.errors`,
`core.navigation` and `api.nav` sources as read-only C assets, then exercises real
error handling and queued navigation. `tools/pack_core.py` pins all three source
hashes; changed sources fail generation. It only skips the navigation file's UTF-8
BOM (original bytes and CRLF remain hash-bound). Host and IDF use the same generator.
The core profile has exact-name `require`, base/table helpers and per-state cache;
no package, filesystem loader, native libraries, dynamic code or output globals.
It retains the 256 KiB allocator ceiling, protected allocation and cooperative
deadline. This is a trusted fixed diagnostic, **not an untrusted-code sandbox**.

**The default/root profile is still probe-only.** The separate `profiles/display`
profile now wires the real BSP bridge → Board Manager → display presenter
baseline → Loom LVGL session path and renders a small diagnostic screen. This
proves only the display/touch owner path. Stage 480 additionally resolves the
already-initialized Board Manager `nand_flash` handle, queries its mounted
LittleFS capacity and registers `/nand` as DATA plus `/system` as SYSTEM through
`claw_paths`. It does not initialize a second device, format storage, create
directories or publish a storage capability. Stage 482 adds
`loom_system_read()` for the fixed Lua bytes inside the display image, with no
VFS mount or DATA fallback. A readable resource or diagnostic display is not
a running Launcher and does not grant Runtime verification.
Consequently this diagnostic image must not replace a working device application.
Autostart is opt-in and disabled. The official adapter's automatic image acceptance
is disabled as well. Its explicit installation-accept RPC is distinct from the
Loom `runtime_verified` flag and cannot prove Launcher health.

Stage 484 connects the fixed Lua `storage`/`json` modules and an IDEA entry path
to the existing ESP-Claw `cap_lua` job owner. A read-only `/system` VFS adapts
the embedded resources to the runner's file-based loader; it exposes only the
70 pinned Lua files and rejects writes, truncation, append, creation and
directory operations. The display profile registers and starts the owner; a
separate, non-capability admission permits one manual START to run only a
bounded smoke of `/system/core/manifest.lua`. It
does not run `main.lua` or `bootstrap.lua`, create DATA directories, start the
Launcher, or claim Runtime verification. The legacy DATA release bootstrap is
pinned for provenance, not an IDEA entry point: it reads releases from DATA and
may write release state.

`tools/display_closure.py` now audits a fixed **retained local274 configured**
display dependency catalog (including IDF implicit common requirements) before
copying non-SDK component bytes into a new, inert `.deps/<name>/components` tree.
The catalog itself, full component file sets, configuration, external generated
sources and missing-source set are hash-bound. Symlinks, extra/changed files,
unresolved edges and existing destinations/reports are rejected. A failed stage
remains consumed. No CMake/YAML is executed or relocated and no SDK is installed.
This is not a fresh IDEA dependency resolution or an upstream signature check.
The retained graph has missing generated sources; they remain explicit gaps, not
placeholder C files. `configured_sources_complete`, `idea_graph_resolved`,
`owner_initialized`, `runtime_ready` and `deployment_ready` remain false.

Run `python -B tools/display_closure.py --stage <new-direct-child-of-.deps>
--report <new.json>` for a deliberate new preparation; inspect the report before
any separate integration. `python -B -m unittest discover -s tests -p
test_display_closure.py -v` exercises graph/filesystem failure behavior, not LVGL,
LCD/touch, owner lifecycle or device execution. Existing application build and
capability gates are unchanged. Do not add the inert stage to EXTRA_COMPONENT_DIRS
without a separately reviewed profile and fresh IDF configure/build.

`tools/display_profile.py` prepares that separate compile-only profile in a new
direct child of `.deps`. It preserves the 45 retained component trees and board
relative layout without executing the legacy top-level SDK patcher. The copied
trees live directly at project-root `components/`, `boards/`, `vendor/` and
`third-party/`, not under an extra `source/` wrapper. Prepare and pre-build
validation call the pinned, installed Board Manager read-only artifact/path
helpers: all eight generated files and the relative board directory must match.
Assist preflight remains error-level 2, with both skip flags forced to zero.
The only reviewed source overlay replaces the copied USB console CMake file
with `profiles/display/usb_hs_console.CMakeLists.txt`: exactly one added
`PRIV_REQUIRES esp_timer` line. Both before/after bytes are SHA-bound; the original
is retained at `provenance/usb_hs_console.CMakeLists.txt` outside the build graph.
Prepare rejects drift, duplicate application and provenance collisions before
claiming a stage; pre-build validation checks both files and overlay metadata.
Historical sources, failed candidates and SDK are not patched. Session335 reached
a fresh graph/compile but failed on this missing private dependency; the overlay
was verified by session336's fresh 197-component graph and real USB console
object compilation. That single build then failed on historical generated board
code referencing disabled audio/I2S features; it did not link an application.
Session334's extra-wrapper failure and session335/336 failed builds remain sealed.
Local Component Manager overrides select only `georgik/lua`; the diagnostic `loom_lua`
engine is not linked. The legacy USB adapter 3.0.0 is retained as provenance but
not selected: Iris explicitly requires <3.0, so this profile binds the existing
native adapter 2.4.0, tinyusb 0.21.0~6 and mdns 1.12.0 instead, with separate tree
hashes. This selection still requires a real fresh configure and compile check.
The default main entry uses `loom_platform_lua_probe.c` and remains probe-only.
The display profile uses `loom_platform_display.c` and owns the real display
chain described above, but keeps autostart and automatic image acceptance
disabled. Curated
defaults do not import the historical full sdkconfig or board_manager.defaults.
`tools/board_features.py` now checks four generated C files and the generated
Board-specific declarations (including subtypes) against explicit profile
defaults before claiming any stage. Header/declaration disagreement, ambiguous
booleans, missing inputs and conditional sources are rejected. A generated
BMGR_CONFIG_OVERRIDE comment is accepted only with its unique matching enabled
assignment later in the same generated defaults; no other historical defaults
are imported. Copied inputs and feature metadata are checked again at prepare
readback and pre-build validation. This is a conservative text preflight, not
Kconfig evaluation, hardware initialization or a Runtime test. The current full
legacy board is intentionally rejected: display-only board generation is still
required, not automatic enabling of audio, camera, buttons or LEDC. The project's
explicit CMake SDKCONFIG_DEFAULTS takes precedence over the Board Manager's
environment append; suppressing warnings would not repair the generated inputs.
`tools/display_board.py` provides the separate, generation-only step. Its explicit
`profiles/display/board-selection.json` selects five devices (USB console, LCD
power, LCD, touch and NAND) and three peripherals. Complete selected YAML entries,
two board C translation units, their header and two local board components are
copied from the pinned historical board; the original board-info bytes remain
provenance, including its full-board description. The boot-splash dependency is
preserved. Unselected board C files and full historical defaults are excluded.
The pinned Board Manager is copied in full because generation writes its own
Kconfig. A recording owner can call `display_board.execute()` once, bounded to
60 seconds, with network and all writes outside that new stage denied. Generated
features, device/peripheral entries, custom types, source layout and local paths
are verified, then all generated bytes are bound for readback. Registry versions
are recorded, not resolved. This does not yet replace `display_profile` inputs or
run IDF configure/build; subsequent integration must retain the reviewed USB
`esp_timer` overlay. Host fixtures never execute the real generator. Generation
success alone cannot establish a compiled application, initialization or Runtime.
The recording owner may call `display_profile.execute(stage, new_evidence,
recording_deadline=...)` once: only `app partition-table`, at most 300 seconds,
with network access and SDK writes denied. Failed stages/builds remain consumed;
there is no resume, bundle, installation or device command. Even a successful
compile/link would not establish Runtime or deployment readiness.

The 2026-11-30 stage 479 display build completed `app partition-table` once with
the real ESP-IDF graph. Its receipts record a successful host/build milestone,
but `capabilities=0`, `runtime_ready=false`, `deployment_ready=false`, and
`device_requests=0`. No device operation was performed.

The 2026-12-01 stage 480 build adds `loom_storage` to that graph. Its one-shot
owner resolves the Board Manager's already-initialized NAND handle and wires
the logical DATA/SYSTEM roots; it does not publish `LOOM_CAP_STORAGE` because
the SYSTEM image and fixed Runtime assets are not present yet. The new build
also completed `app partition-table` once (BIN 949,760 B); host storage tests
passed 10/10 and the full offline suite remained 275/275. This is still a
compile/host milestone, not a device or Runtime acceptance.

Stage 481 adds a fixed, 70-file SYSTEM Lua candidate covering
`bootstrap.lua`, `main.lua` and `ui/launcher.lua`. The pins describe exact
working-tree bytes, including uncommitted candidate code, not a released
Runtime. Both display preparation paths create `runtime-assets/` and a
deterministic `SYSTEM-ASSETS.json`. Source and stage are checked against the
same fixed sizes and SHA-256 values, independent of the generated receipts.
Missing/extra files, drift and symlinks fail verification. The display build
wrapper rechecks before launching IDF, and CMake runs the same checker during
configuration. To check a staged snapshot without building:

```sh
python3 -B tools/pack_runtime.py --check-stage .deps/display-build-481/runtime-assets
```

Stage 481 only staged the bytes. Stage 482 generates C constants from that same
checked snapshot at configure time and links them in the display profile.
`loom_system_read()` accepts an exact `/system/<pinned-name>.lua` path plus its
length; it verifies SHA-256 before returning a const byte span and leaves the
span empty on failure. No write operation or general filesystem interface
exists. The display diagnostic checks the fixed Launcher asset without
executing it. No mount, Lua execution, new capability, or partition change is
introduced. The default/root probe does not use this provider.

Stage 484 adds the separate read-only VFS adapter and links the retained
`cap_lua`, `lua_module_json` and `lua_module_storage` components. The successful
`app partition-table` build was followed by final-BIN readback of all 70 assets;
the asset index, hashes and partition table matched the 482 baseline. The
focused `tests/test_display_profile.py` suite passed 51/51. This remains an
offline compile/integrity milestone: `runtime_ready=false`,
`deployment_ready=false`, `device_requests=0`; no START RPC, flashing, reset,
screen check, Launcher execution or remote-debug validation was performed.
The first 483 VFS compile failure is retained as sealed evidence and is not
reused as a build input.

The previous START gate required all four Runtime capability bits and therefore
could not reach the 484 smoke from the display profile (`0x0c`). The offline
follow-up adds an explicit one-shot diagnostic admission instead. It is not
reported in the status capability mask, is consumed before dispatch (including
failure/expiry), does not set `submitted` or `runtime_verified`, and does not
relax the full Runtime or UI test gates. Autostart remains disabled. The 485
follow-up passed 16 C control/RPC host scenarios and 51 display-profile checks,
but its single S31 build timed out during compilation after 195 seconds. Stage
486 also timed out, at 300 seconds. Neither stage produced an application image.

Stage 487 turns off only `CONFIG_LV_BUILD_EXAMPLES` in the display profile. Its
resolved Ninja graph drops all 257 example objects and keeps LVGL core and demos.
The S31 app and partition table built in 212.5 seconds. An independent, read-only
audit verified the unchanged partition table, all 70 Lua assets in the final BIN,
and the linked one-shot START path. The recorded wrapper's duplicate-sdkconfig
error is retained; it came from an identical compatibility alias in both stages.
This is an offline image candidate only: no device, boot, or Runtime validation.

`tools/display_build.py` integrates sealed display-board-338 into a fresh build
stage, preserving original generated bytes and only relocating two reviewed text
files. Session339 reached real compilation but failed because the selected NAND
code requires its layered API while `NAND_FLASH_ENABLE_BDL` defaults to n. The
display profile now explicitly enables only that required BDL switch.
`tools/nand_contract.py` checks the pinned board call, guarded declaration and
implementation, Kconfig default/dependency and unique explicit enabled default
before copying. Prepare/readback and pre-build validation bind the contract;
post-build audit separately checks the real resolved sdkconfig. This conservative
text check is not general C/Kconfig evaluation or permission to mount/write NAND.
No legacy API fallback, warning suppression, full-board defaults or device
initialization is added. Capabilities and Runtime/deployment readiness stay zero.

For the fixed core profile, run `python3 -B tools/verify_core.py --output <new.json>`
and `python3 -B -m unittest discover -s tests -p test_pack_core.py -v` from this
directory. The core verifier uses real source modules and real pinned Lua, not a
mock interpreter. Regenerate assets only in a new build/output directory when
updating reviewed pins; existing mismatched generated outputs are not overwritten.

## Pinned upstream

`esp-mosaico-utils` commit `c5688aec14fa943ecd3813338cf9b7030dc03734`:

- [ESP-Iris API](https://github.com/esp-mosaico/esp-mosaico-utils/blob/c5688aec14fa943ecd3813338cf9b7030dc03734/ESP-Iris/components/esp_iris/include/esp_iris.h)
- [Native template](https://github.com/esp-mosaico/esp-mosaico-utils/tree/c5688aec14fa943ecd3813338cf9b7030dc03734/mosaico-tools/templates/hello_world)
- [Retained product contract](https://github.com/esp-mosaico/esp-mosaico-utils/blob/c5688aec14fa943ecd3813338cf9b7030dc03734/mosaico-tools/product_contract.json)

Archive SHA-256: `d8c9527e626ccdfc4ba7655ca34c254f448dc6ab09a6f1d4a2fba54ca1e50aaa`.
The unpacked checkout is isolated under `.deps/esp-mosaico-utils-<commit>/`.
No upstream sources are modified. `system-update-bundle` is the official optional
`.irisfw` target; a bundle is not built or installed by the host tests.

## Local validation

With the pinned checkout prepared and Apple clang available:

```sh
python3 -B tools/verify.py --output /tmp/loom-idea-verification.json
```

The output path must not exist. This compiles the C core and RPC against the
actual upstream Iris header with ASan/UBSan, then runs behavioral host scenarios.
Only IDF error constants are stubbed; no hand-written Iris ABI is substituted.

ESP-IDF 6.2 + ESP32-S31 tools are needed for `idf.py -B build build`.
The old `tools/native_build.py` and its consumed attempts are sealed. New recording
owners import `tools/native_build_v2.py:execute()` in their main thread and supply
the real monotonic recording deadline; see [SUPERVISION.md](SUPERVISION.md).
Each attempt uses an exclusive `.deps/build-v2/<run-id>` and evidence directory.
It never runs flash, monitor, recover, install or any device transport command.
The existing SDK is reused as-is, including its five pre-existing dirty files.
USB support is compiled into the diagnostic image, not exercised on a device.

Session 321 produced a 342752-byte diagnostic application image. Local ESP32-S31
image integrity and application partition size checks passed. The full firmware
build failed: its bootloader is 128 bytes over the retained layout limit. The
separate application build also lost its original exit receipt when an outer
recording deadline killed the supervisor before its separately grouped child.
The child finished later; artifact checks do not repair that supervision failure.
Do not reuse this session's consumed build attempts. First validate process-group
cleanup, timeout receipts and recording budgets with fake processes in a new
session. No `.irisfw` package or runnable Loom Runtime is established by this image.

Sessions 322/323 retained the initial supervision failures and then passed 29 fake
process tests. Session 324 exercised v2 against real IDF builds under fresh dual
recording: `app partition-table` exited 0 in 67.685699 s, with a valid 342752-byte
ESP32-S31 application and valid application-partition size. A separate, new full
build exited 2 in 34.646679 s: the bootloader remains 24704 bytes against the fixed
24576-byte window (128 bytes over). Both receipts report complete group cleanup;
both groups were independently checked absent. This is a reliable app-build
milestone, **not a successful complete firmware build or Runtime deployment**.

The effective bootloader configuration already selects size optimization and
error-only logging. Upstream additionally compiles the selector, splash and NVS
paths with `-Oz`; reducing logging from INFO is not a valid explanation or fix.
The retained partition ABI, recovery selector, rollback and image verification
were not weakened. Bootloader size remains an explicit next gate.

The project-local `bootloader_components/loom_boot_size` configuration component
adds `PRIVATE -Oz` only to the bootloader's `esp_image_verify` static library,
which the pinned upstream size-optimization list omitted. IDF discovers it only
in the bootloader subproject. Its early dependency expansion is side-effect free;
normal configuration rejects app builds, missing, non-static or imported targets.
It changes no verifier source, partition offset, recovery or rollback setting.
`tests/test_boot_size.py` uses real CMake with fixture targets to check this scope;
these are configuration tests, not verifier-semantics or hardware tests. Inspect
fresh full-build receipts, effective commands and image sizes before claiming
that the hook resolves the size gate. No old consumed build is resumed.

Session 326 passed all 8 hook-configuration tests, then one new full build exited
2 in 38.714030 s. The hook was discovered and bootloader verifier commands end in
\`-Oz\`; application verifier commands retain \`-Og\`, with no application \`-Oz\`.
Nevertheless the bootloader remains 24704 bytes, 128 bytes over its fixed window:
this candidate provides **zero measured size saving and is not a size fix**.
No new application image or bundle was generated, and no device was accessed.

The new image header reports DIO while effective configuration selects QIO. The
pinned SDK intentionally derives the header/elf2image mode as DIO for QIO and
initializes quad mode in the bootloader; the application descriptor's flash-mode
field is 1 (QIO), verified in the generated image. This is an offline metadata
consistency check, not evidence that a device booted successfully.

## Offline application-only bundle

`tools/native_bundle.py:execute()` uses a fresh supervised `app partition-table`
build, the pinned official `prepare_system_update.py`, and the official lightweight
`system_update_bundle.py`. It does not invoke Gateway or build/replace the retained
Recovery bootloader. Recording owners supply the real monotonic deadline. Only
the application and partition table enter the unsigned local `.irisfw`; the exact
retained ABI, checksum, identity, offsets, archive members and byte-identical
payloads are checked again with the official loader and local checks. No device
trust policy is changed. This is not an installer; do not deploy this diagnostic
image. Actual image checks and real build/package receipts remain required.

Focused fixture tests: `python -B -m unittest discover -s tests -p test_native_bundle.py -v`.
They test package acceptance/rejection, not ESP image integrity or Runtime health.
The existing environment has cryptography 50.0.2; upstream Gateway requirements
specify >=43,<47. This lightweight path is tested with the installed version, not
claimed to reproduce the Gateway's dependency lock. No network dependency install
or Gateway service startup is required.

Session 327 passed 21 focused tests and one new app-build/stage/package/verify
process exited 0 in 71.501330 s. It produced a 342752-byte diagnostic application
and a 184516-byte unsigned `.irisfw`. Independent esptool image checksum/hash,
IDF partition-capacity/layout and ELF SHA-256 checks passed. The archive contains
only `manifest.json`, `ota_0.bin`, and the 4096-byte padded partition table; the
application bytes match the new build exactly. No bootloader binary was generated.
The 128-byte full Recovery-build excess is a separate unresolved issue, not a
prerequisite for producing this app-only package. No hardware compatibility,
installation, Launcher readiness, or Runtime health has been established.

## Loom RPC v1

Application service `0x4c4f`, little-endian binary integers. This protocol is
inside Iris RPC; it does not replace or fork the Iris transport protocol.

| Method | Request payload | Response |
| --- | --- | --- |
| 1 status | empty | 20 bytes: result, schema, attempted, submitted, verified, job state, job result, reserved; u32 capabilities at 8; u32 job id at 12; reserved at 16 |
| 2 start | empty | 8 bytes: result at 0, reserved 1-3, u32 job id at 4 |
| 3 test | u16 fixed test id | same as start |
| 4 result | u32 job id | 8 bytes: result, state, job result, reserved; u32 job id at 4 |

Results: 0 OK, 1 invalid, 2 busy, 3 unsupported, 4 not ready, 5 expired,
6 failed, 7 duplicate. States: 0 none, 1 queued, 2 running, 3 succeeded, 4 failed.
Fixed tests: 1 Lua smoke, 2 real UI/touch readiness. They currently return unsupported.
Start/test require Iris deadline 1..10000 ms and a nonzero request id. Request IDs
must not be reused within this boot; duplicate detection retains only the last job,
not a cross-session idempotency ledger. Payload paths, eval and shell commands are
not accepted. Responses fit 20 bytes; insufficient output buffers fail without a job.

Full Runtime capabilities require storage, Lua, real display and touch together
(mask 15). The display profile may expose only display/touch (`0x0c`) plus its
separate, manual one-shot diagnostic START admission; that admission runs the
fixed manifest smoke and is not a Runtime capability. START is consumed before
dispatch, including expiry/failure. A diagnostic completion does not set
`submitted` or `runtime_verified`; the Runtime owner must explicitly verify the
Launcher and UI before TEST becomes available.
Providers must cooperate with deadlines; this is not hard preemption of stuck Lua.

## Isolated real-Lua engine probe

`georgik/lua` is pinned at `5.5.0~7`, the version in the existing ESP-Claw build's
lock. `tools/prepare_lua.py` verifies a SHA-256-pinned `CHECKSUMS.json`, all 116
listed files and the exact file set, rejects symlinks/tampering, and copies into
a new `.deps/lua_5_5_0_7/` once. It never changes the historical cache, downloads,
installs dependencies, or resumes an existing destination. The copy is verified
again. Its official CMake lists exactly 32 library sources (not the Lua CLI).
The original `include/luaconf.h` selects 32-bit integers and numbers; host and IDF
compile the same sources/configuration, with static assertions on those widths.
The pinned configuration references `CONFIG_LUA_MAXSTACK` but does not include
`sdkconfig.h`. This project fixes the default to 1000000, rejects configuration
drift, and exports that definition publicly from the Lua component after IDF
configuration. Host verification reads the same default and defines it for every
object and all 32 library sources; the probe also asserts the effective value.
This is a virtual Lua stack ceiling, not a C-task stack allocation or a replacement
for the separate 256 KiB allocator quota. Upstream dependency bytes stay unchanged.

Prepare from a local component directory, with a fresh report path:

```sh
python -B tools/prepare_lua.py --source /path/to/georgik-lua-component --report /tmp/new-lua-pin.json
python -B tools/verify_lua.py --output /tmp/new-real-lua-tests.json
```

The public probe executes only a fixed arithmetic script returning integer 42,
with a fresh state, no standard libraries, no file/OS/package/debug/coroutine or
eval interface, and at most 256 KiB of Lua allocator requests. Every 100 Lua
instructions it checks an absolute monotonic deadline; the platform uses 100 ms.
Parsing is bounded to 4096 input bytes in the internal test seam and checked
afterwards, not hard-preempted. C stack, allocator overhead and host scheduling
are outside that quota. Lua errors and allocation failures occur inside a
protected call; each state is closed before returning. This is **not** a general
untrusted-code sandbox, ESP-Claw `cap_lua`, persistent job owner, or Loom Runtime.
The private text runner is never registered with RPC. Remote start/test remain
unsupported: the four-capability gate and `runtime_verified=false` are unchanged.
The pinned Lua 5.5 API takes a third string-hash seed argument to `lua_newstate`.
This fixed diagnostic uses an explicit deterministic seed, not cryptographic
randomness; this choice is not intended for an arbitrary-script service.

Host verification builds the actual 32 upstream library sources with ASan/UBSan,
tests fixed success, syntax/runtime errors, bytecode refusal, missing library
globals, deadlines, allocation exhaustion/low-memory initialization, strict
results, repeated close, and every partial capability mask. An IDF build only
proves linking; it does not establish that the startup probe ran on a device.

## Sealed display board build

`tools/display_build.py --prepare <new .deps child> --report <new report>`
copies the sealed `display-board-338` display-only generation into a fresh IDF
project. It does not rerun the generator. The two generated path-bearing text
files are relocated with exact originals and before/after fingerprints retained.
The USB console's pinned private `esp_timer` dependency remains applied.
Historical component copies are provenance, not a claim of a minimal dependency
graph or enabled audio/sensors. A fresh configure/compile determines the graph.
The bounded `execute` API runs only `app partition-table`, once, with network
denied and repository writes limited to the new stage. No install/flash/run API
is exposed. The main uses unavailable hardware providers, capabilities zero,
and no autostart; linking does not establish display/touch or Runtime readiness.

## Still unverified

Complete Recovery firmware build, device installation, actual Lua/LVGL/BSP integration, screenshots,
pointer input, source-level Lua debugging, hardware auto-run and device tests are
separate gates. Host PASS does not satisfy Mosaico C01-C10. No device operation is
authorized by this README or by choosing the IDEA development route.
