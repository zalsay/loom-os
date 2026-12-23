"""Offline checks: native LVGL touch and real ai-education request parser."""
import argparse
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import wave
import base64

from build import CAND, ROOT, load, pack_runtime, runtime_pins


def wire(work):
    binary = work / "wire"
    subprocess.run(["clang", "-std=c11", "-Wall", "-Wextra", "-Werror", CAND / "test_wire.c",
                    "-o", binary], check=True, timeout=20)
    subprocess.run([binary], check=True, timeout=5)
    for size in (2, 640, 1280, 1920, 256000):
        raw = subprocess.check_output([binary, str(size)], timeout=5)
        parsed = json.loads(raw)
        with wave.open(BytesIO(base64.b64decode(parsed["audio"], validate=True))) as wav:
            assert wav.getnchannels() == 1 and wav.getsampwidth() == 2 and wav.getframerate() == 16000
            assert wav.getnframes() * 2 == size
            assert wav.readframes(size // 2) == bytes(i & 255 for i in range(size))
        (work / f"{size}.json").write_bytes(raw)
    print("PASS C producer WAV and Base64 including all padding cases and 8-second limit", flush=True)


def receiver(work):
    module = ROOT.with_name("ai-education") / "backend/modules/model-request"
    overlay = work / "go-overlay.json"
    overlay.write_text(json.dumps({"Replace": {
        str(module / "modelrequest/loom_528_fixture_test.go"): str(CAND / "receiver_test.go")}}))
    subprocess.run(["go", "test", "-mod=readonly", "-overlay", overlay, "-run", "^TestLoom528VoicePayload$",
                    "-count=1", "-v", "./modelrequest"], cwd=module, check=True, timeout=90,
                   env={**os.environ, "LOOM_VOICE_FIXTURES": str(work), "GOTOOLCHAIN": "local",
                        "GOPROXY": "off", "GOSUMDB": "off"})


def ui(work, output, ffmpeg):
    prev = load("preview514", CAND.with_name("app_lifecycle_514") / "preview.py")
    binary = prev.compile_host(work)
    assets, data = work / "assets", work / "data"
    with runtime_pins() as binding:
        pack_runtime.copy_to(assets, ROOT, binding)
    prev.pack(ROOT / "examples/org.loom-os.hello", data / "loom-os/packages")
    prev.host.run(binary, CAND / "preview.lua", assets, work,
                  env={**os.environ, "LOOM_PREVIEW_DATA": str(data)})
    frames = {}
    for path in sorted(work.glob("*.ppm")):
        head = b"P6\n480 480\n255\n"
        raw = path.read_bytes()
        assert raw.startswith(head) and len(raw) == len(head) + 480 * 1440
        frames[path.stem] = [raw[i:i + 1440] for i in range(len(head), len(raw), 1440)]
    assert len(frames) == 11
    assert frames["01-home"] == frames["03-home-return"] == frames["10-cancelled"]
    assert len({b"".join(rows) for rows in frames.values()}) == 9
    output.mkdir(mode=0o700)
    for name, rows in frames.items():
        prev.host.png(output / f"{name}.png", rows)
    if ffmpeg:
        # State-by-state host replay, expressly not an actual camera/device capture.
        for index, source in enumerate(sorted(output.glob("*.png"))):
            (work / f"frame-{index:02d}.png").symlink_to(source)
        replay = output / "host-voice-preview.mp4"
        vf = ("fps=30,pad=480:526:0:46:color=0x151619,"
              "drawtext=fontfile=/System/Library/Fonts/Supplemental/Arial.ttf:"
              "text='LOOM VOICE   /   LVGL HOST PREVIEW':fontsize=16:fontcolor=white:x=16:y=14")
        prev.host.run(ffmpeg, "-nostdin", "-loglevel", "error", "-n", "-framerate", "1/2",
                      "-i", work / "frame-%02d.png", "-vf", vf, "-an", "-c:v", "libx264",
                      "-pix_fmt", "yuv420p", "-movflags", "+faststart", replay)
        prev.host.run(ffmpeg, "-nostdin", "-loglevel", "error", "-xerror", "-i", replay, "-f", "null", "-")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=("wire", "ui"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--ffmpeg", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix=f"loom-528-{args.check}-") as folder:
        work = Path(folder).resolve()
        if args.check == "wire":
            wire(work)
            receiver(work)
        else:
            if not args.output or args.output.exists() or args.output.is_symlink():
                parser.error("UI check requires a new output path")
            ui(work, args.output.absolute(), args.ffmpeg)
