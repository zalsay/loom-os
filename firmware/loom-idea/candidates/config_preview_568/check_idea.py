"""Compare the exact 566 and 568 SYSTEM assets in the pinned native LVGL host."""
import argparse
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

import build
import layout

CAND = Path(__file__).resolve().parent
PREP = build.ARCH.with_name("2026-12-18-ep04-idea-558-a5-prep")
OLD_TEST = CAND.with_name("paired_install_565") / "test_idea.lua"
TEST_PIN = "621a03af52171748194956254a6ba84992943dc83e75a54c5500d62ed252fcf5"


def load(name, path):
    spec = spec_from_file_location(name, path)
    mod = module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def check(out):
    _, raw, _, manifest = build.baseline()
    _, _, prior = build.b562.native_base()
    load("pack_runtime", CAND.parents[1] / "tools/pack_runtime_candidate.py")
    sdk_overlay = sys.modules.pop("overlay", None)
    try:
        preview = load("loom_568_preview", CAND.with_name("app_lifecycle_514") / "preview.py")
    finally:
        if sdk_overlay is not None:
            sys.modules["overlay"] = sdk_overlay
    with TemporaryDirectory(prefix="loom-568-host-") as tmp:
        work = Path(tmp).resolve()
        test = build.pin(OLD_TEST, TEST_PIN)
        test = layout.replace(test,
            '    assert(runtime.state().status_height==32 and runtime.state().title:is_valid())',
            '''    assert(runtime.state().status_height==32 and runtime.state().title:is_valid())
    runtime.set_title("Status")
    wait(); snap("status")
    runtime.set_title("Loom OS")
    wait(); snap("returned")''')
        check_script = work / "565-test-with-status.lua"
        check_script.write_bytes(test)
        binary = preview.compile_host(work)
        rendered = {}
        for version in ("566", "568"):
            run = work / version
            run.mkdir()
            assets = run / "assets"
            build.collect_system(assets, prior, raw, manifest, shift=version == "568")
            data = run / "data"
            packages = data / "loom-os/packages"
            packages.mkdir(parents=True)
            for source in sorted((PREP / "待测包").glob("*.json")):
                shutil.copyfile(source, packages / source.name)
            preview.host.run(binary, check_script, assets, run,
                             env={**os.environ, "LOOM_PREVIEW_DATA": str(data), "LOOM_UI_VERSION": "565"})
            def frame(name):
                header = b"P6\n480 480\n255\n"
                pixels = (run / ("565-" + name + ".ppm")).read_bytes()
                assert pixels.startswith(header) and len(pixels) == len(header) + 480 * 480 * 3
                return [pixels[i:i+1440] for i in range(len(header), len(pixels), 1440)]
            rendered[version] = {name: frame(name) for name in ("home", "status", "returned")}
        old, new = rendered["566"]["home"], rendered["568"]["home"]
        delta = layout.TITLE_PX - layout.PREVIOUS_PX
        tone = b"\0\0\0"
        def bounds(frame):
            return {(x, y): frame[y][3*x:3*x+3] for y in range(32) for x in range(480)
                    if frame[y][3*x:3*x+3] != tone}
        prev_ink, new_ink = bounds(old), bounds(new)
        assert len(prev_ink) > 50 and {(x + delta, y): v for (x, y), v in prev_ink.items()} == new_ink
        assert old[32:] == new[32:], "anything below the status bar moved (including Settings)"
        assert rendered["566"]["status"] == rendered["568"]["status"], "dynamic status title must not move"
        assert old == rendered["566"]["returned"] and new == rendered["568"]["returned"]
        old_x = min(x for x, _ in prev_ink)
        new_x = min(x for x, _ in new_ink)
        out.mkdir(mode=0o700)
        for ver, frame in (("566", old), ("568", new)):
            preview.host.png(out / (ver + "-home.png"), frame)
        print(f"PASS native 480x480 LVGL pixels: first visible Loom OS x={old_x} → {new_x}; "
              f"all glyph pixels +{delta}px and identical y, dynamic status, transparent background and Launcher/Settings unchanged.",
              flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("new_output", type=Path)
    args = p.parse_args()
    if args.new_output.exists() or args.new_output.is_symlink():
        p.error("new output directory required")
    check(args.new_output.absolute())
