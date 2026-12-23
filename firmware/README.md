# Firmware source snapshot

`esp-mosaico-claw/` is a source snapshot exported from Espressif's
[esp-mosaico-claw](https://github.com/esp-mosaico/esp-mosaico-claw) repository
at commit `2e1017e42d507cd9216d4da5b2c7d45cb2007971` (Apache-2.0). The snapshot
is not a standalone Git checkout and has no nested `.git` directory. Its two
upstream submodules are intentionally unpopulated in this project snapshot:

- `third-party/esp-claw` at `62aaeed7de8f3055615448620dd00ed39fd6af13`
- `third-party/esp-mosaico-utils` at `ca2f9c1eae4d95cd11ca49487949a8f5e7a39f9c`

Do not run `git submodule update` from this Loom OS repository: the outer
repository owns this snapshot as ordinary files, not as the upstream Git
superproject. For a firmware build, create a separate upstream Git checkout,
pinned to the same commit, then initialize its submodules there. The automated
driver below uses the ignored project-local `.build-cache/`; the manual example
uses a new temporary directory:

```sh
loom_firmware_source="/Users/sisu/Documents/dev/loom-os/firmware/esp-mosaico-claw"
build_root="$(mktemp -d /tmp/esp-mosaico-build.XXXXXX)"
git clone https://github.com/esp-mosaico/esp-mosaico-claw.git "$build_root/source"
git -C "$build_root/source" checkout --detach 2e1017e42d507cd9216d4da5b2c7d45cb2007971
git -C "$build_root/source" submodule update --init --recursive
cp "$loom_firmware_source/components/mosaic_ui/mosaic_ui.c" \
   "$build_root/source/components/mosaic_ui/mosaic_ui.c"
cp "$loom_firmware_source/components/mosaic_ui/mosaic_charging_screen_policy.h" \
   "$build_root/source/components/mosaic_ui/mosaic_charging_screen_policy.h"
cd "$build_root/source"
source /path/to/esp-idf/export.sh
python -m pip install -r requirements.txt
idf.py bmgr -c ./boards -b esp_mosaico
idf.py build
```

This is an unexecuted build recipe, not a build result. Replace the ESP-IDF
path with a prepared ESP-IDF >=6.2 environment supporting ESP32-S31. The current
`mosaic_ui` and `mosaico_camera_service` manifests require >=6.2; ESP-IDF 6.1 is
not compatible even though it supports the chip. Both local
files must be overlaid: building an untouched upstream checkout does not
include this change. No flash command is part of this recipe.

The checked-in snapshot carries a narrow local behavior change in
`components/mosaic_ui/mosaic_ui.c`: a valid battery gauge report with
`available && charging` inhibits Hub idle-screen sleep. Starting charge cancels
the timer and requests wake through the existing screen power task; stopping
charge re-arms the configured timeout as a fresh full interval. A timeout of
zero still means never sleep. Missing/invalid battery telemetry is treated as
not charging, preserving ordinary timeout behavior. USB connection by itself
is not used as a charging signal. Battery sampling and low-battery shutdown
protection are unchanged; user timeout storage/defaults are unchanged.

Run the host regression suite with:

```sh
python3 -m unittest discover -s tools/tests -v
```

The charging policy header is compiled and exercised by a small `clang` host
harness as part of that suite. This validates the C policy, not the ESP-IDF
firmware build. The recorded ESP32-S31 build, link, official-format packaging,
and independent artifact checks completed successfully on 2026-10-17. The 34
host tests also passed. Artifacts are in
[`artifacts/2026-10-17-charging-idf62-09/`](artifacts/2026-10-17-charging-idf62-09/),
including the 6,558,928-byte main BIN, its ELF, all mapped images, metadata,
and the official-format TAR.GZ. This is a locally patched 0.5.0 build; it has
not been flashed or validated on the device. See the
[artifact validation record](ARTIFACT-VALIDATION-2026-10-17.md).

## Resumable build driver

`tools/mosaico_build.py` prepares a separate patched checkout, a private ESP-IDF
checkout at `7b9cc1ac79f865983f59bb8ff3ff43eb74ff1dbe` (6.2 development version),
S31 tools, Python environment, pip/component caches, and the normal board build.
It does not invoke flash, monitor, erase, reset, or upload commands. It never
modifies a shared/system ESP-IDF; this matters because upstream CMake patches
its ESP-IDF checkout during configuration.

The fixed SDK reports 6.2 but predates the MCPWM resolution accessor required
by this ESP-Claw revision. The driver applies a narrowly scoped official API
backport from Espressif commit `9a97f6c54ec638111ce55cd36581b3c192f15207`,
checking the SDK pin and both target files' before/after hashes. Patch and
provenance are in `tools/mosaico_patches/`; they are recorded in the artifact
manifest. The SDK pin and dependency constraints remain intact.

An isolated package-input view adapts the retained recovery manifest's path
for the unchanged official packager, preserving the real images and flash
map. The official-format archive and generated `flash_args` identify the
installation inputs; other retained bootloader/partition outputs are debug
evidence and must not be substituted into that map.

For the authorized live workflow, run this argv through the Otty dual-recording
gate, using the verified Python >=3.10 executable for this machine:

```sh
python tools/mosaico_build.py continue --budget-seconds 540 \
  --build-id 2026-10-17-charging-idf62-09 --session-id ACTUAL_CAPTURE_SESSION_ID
```

The stages share one finite deadline and completed stages are retained for a
later recorded invocation. All mutable build inputs/outputs remain under
`firmware/.build-cache/`; verified packages, if successfully produced, go to a
new immutable `firmware/artifacts/<build-id>/` directory. A prepared driver or
passing host test is not evidence that firmware compilation succeeded. See
[the dated build record](BUILD-RECORD-2026-10-17.md) for actual outcomes and
recording sessions; no merged BIN or device validation is implied.
