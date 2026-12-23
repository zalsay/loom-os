"""Run the pinned main.lua and independent Hello package with native host LVGL."""
import argparse
import os
import subprocess
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

CAND = Path(__file__).resolve().parent
PROJECT = CAND.parents[1]
ROOT = PROJECT.parents[1]
sys.path[:0] = [str(CAND.with_name("stable_pages_512")), str(PROJECT / "tools"), str(ROOT / "tools")]
import overlay
import pack_runtime
from pack_loom_app import pack

host = overlay.load("loom_lvgl_preview", overlay.PREV / "preview.py")


def compile_host(work):
    base, _, files, _, _ = overlay.patches()
    modules = base / "third-party/esp-claw/components/lua_modules"
    cjson = base / host.VENDOR / "espressif__cjson/cJSON"
    for name in ("cap_lua.h", "claw_paths.h"):
        (work / name).touch()
    includes = [work, PROJECT / "tests/storage_shim", cjson,
                modules / "lua_module_storage/src", modules / "lua_module_json/src"]
    # Reuse the preview compiler without editing the frozen 512 sources.
    def run(*args, **kwargs):
        if CAND / "preview.c" in args:
            args = (*args, *["-I" + str(p) for p in includes])
        if args[-1] == work / "preview":
            args = (*args, cjson / "cJSON.c")
        host_run(*args, **kwargs)
    host_run = host.run
    host.run, overlay.CAND = run, CAND
    try:
        return host.compile_host(work, base, files)
    finally:
        host.run, overlay.CAND = host_run, CAND.with_name("stable_pages_512")


def replay(work, out, ffmpeg):
    """One rendered state per tap. Dwell and pointer are for readability only."""
    target = out / "host-replay.mp4"
    frames = sorted(work.glob("tap-*.ppm"))
    assert len(frames) == 13
    filters = ("pad=480:526:0:46:color=0x151619,"
               "drawtext=fontfile=/System/Library/Fonts/Supplemental/Arial.ttf:"
               "text='LOOM   /   LVGL HOST REPLAY':fontsize=17:fontcolor=white:x=20:y=14")
    with subprocess.Popen([str(ffmpeg), "-nostdin", "-loglevel", "error", "-n",
                           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "480x480",
                           "-r", "20", "-i", "-", "-vf", filters, "-an", "-c:v", "libx264",
                           "-pix_fmt", "yuv420p", "-crf", "16", "-movflags", "+faststart",
                           str(target)], stdin=subprocess.PIPE) as proc:
        for path in frames:
            x, y = map(int, path.stem.split("-")[-2:])
            raw = path.read_bytes()[-480*480*3:]
            pressed = bytearray(raw)
            if x and y:
                for j in range(y-16, y+17):
                    for i in range(x-16, x+17):
                        if 12**2 <= (i-x)**2 + (j-y)**2 <= 16**2:
                            index = 3 * (j*480 + i)
                            pressed[index:index+3] = b"\xff\xda\x74"
            for n in range(30):
                proc.stdin.write(raw if n < 23 else pressed)
        proc.stdin.close()
        if proc.wait(timeout=30):
            raise RuntimeError("video export failed")
    host.run(ffmpeg, "-loglevel", "error", "-xerror", "-i", target, "-f", "null", "-")


def preview(work, out, ffmpeg=None):
    binary = compile_host(work)
    assets = work / "assets"
    binding = pack_runtime.collect()
    pack_runtime.copy_to(assets, ROOT, binding)
    data = work / "data"
    package = pack(ROOT / "examples/org.loom-os.hello", data / "loom-os/packages")
    out.mkdir(mode=0o700)
    (out / package.name).write_bytes(package.read_bytes())
    host.run(binary, CAND / "preview.lua", assets, work,
             env={**os.environ, "LOOM_PREVIEW_DATA": str(data)})
    export(work, out, ffmpeg)
    print("PASS host-only Runtime", binding["pin_sha256"], "device requests: 0")


def export(work, out, ffmpeg):
    frames = []
    for name in ("01-empty", "02-install", "03-home", "04-hello", "05-confirm", "06-removed"):
        raw = (work / (name + ".ppm")).read_bytes()
        header = b"P6\n480 480\n255\n"
        assert raw.startswith(header) and len(raw) == len(header) + 480 * 1440
        rows = [raw[i:i+1440] for i in range(len(header), len(raw), 1440)]
        host.png(out / (name + ".png"), rows)
        frames.append(rows)
    assert frames[0] == frames[-1] and len({b"".join(f) for f in frames}) == 5
    montage = []
    for i in (0, 3):
        montage.extend(b"".join(row) for row in zip(*frames[i:i+3]))
    host.png(out / "overview.png", montage)
    if ffmpeg:
        replay(work, out, ffmpeg)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ffmpeg", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="loom-514-") as tmp:
        preview(Path(tmp).resolve(), args.output.resolve(), args.ffmpeg)
