"""Run the resident entry with current SYSTEM assets and host LVGL."""
import argparse
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import overlay as candidate

CAND, PROJECT, ROOT = candidate.CAND, candidate.PROJECT, candidate.ROOT
PREVIEW = CAND.with_name("app_lifecycle_514")
COMPONENT = PROJECT / "profiles/display/components/loom_system_assets"
# 514 and 510 both import their 512 overlay by short name.
sys.modules["overlay"] = candidate.owner
try:
    preview = candidate.load("host514", PREVIEW / "preview.py")
finally:
    sys.modules["overlay"] = candidate
pack = preview.pack_runtime


def compile_host(work):
    _, _, files = candidate.patches()
    for name in (candidate.ENTRY, "main/loom_launcher_control.h", "main/loom_launcher_control_lua.inc"):
        (work / Path(name).name).write_bytes(files[name])
    storage = (PREVIEW / "preview.c").read_text().split("static void open_runtime(", 1)[0]
    (work / "storage_host.inc").write_text(storage)
    bridge = (CAND.with_name("ui_kit_511") / "preview.c").read_text()
    decl = "static uint16_t pixels"
    assert bridge.count(decl) == 1
    (work / "bridge.inc").write_text(bridge.replace(decl, "_Alignas(64) " + decl))
    host = preview.host
    original = host.run

    def run(*args, **kwargs):
        if PREVIEW / "preview.c" in args:
            args = tuple(CAND / "host.c" if arg == PREVIEW / "preview.c" else arg for arg in args)
            args += ("-I", COMPONENT / "include", "-I", COMPONENT)
        if work / "preview" in args:
            args += (COMPONENT / "loom_system_assets.c", "-I", COMPONENT / "include",
                     "-I", work / "generated")
        original(*args, **kwargs)

    host.run = run
    try:
        return preview.compile_host(work)
    finally:
        host.run = original


def driver(work):
    # Keep 514 filesystem, lifecycle, hit testing and frame assertions.
    source = (PREVIEW / "preview.lua").read_text()
    scenario = source[source.index('local control = require'):source.index('    require("core.runtime_control").request_exit')]
    script = (CAND / "driver.lua").read_text()
    assert script.count("-- SCENARIO") == 1
    (work / "test.lua").write_text(script.replace("-- SCENARIO", scenario))


def verify(work, out, ffmpeg):
    binding = pack.collect()
    pack.copy_to(work / "stage", ROOT, binding)
    pack.generate_embedded(work / "stage", work / "generated")
    binary = compile_host(work)
    driver(work)
    data = work / "data"
    package = preview.pack(ROOT / "examples/org.loom-os.hello", data / "loom-os/packages")
    env = {**os.environ, "LOOM_PREVIEW_DATA": str(data)}
    env.pop("LOOM_REMOTE_EXIT", None)
    preview.host.run(binary, work / "test.lua", work, env=env)
    preview.host.run(binary, work / "test.lua", work, "remote", env={**env, "LOOM_REMOTE_EXIT": "1"})
    out.mkdir(mode=0o700)
    (out / package.name).write_bytes(package.read_bytes())
    preview.export(work, out, ffmpeg)
    print("PASS 517 host only:", binding["pin_sha256"], "device requests: 0")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ffmpeg", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="loom-517-") as temp:
        verify(Path(temp).resolve(), args.output.resolve(), args.ffmpeg)
