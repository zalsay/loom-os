"""Host LVGL rendering, touch routing and App lifecycle checks for UI Kit 512."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import overlay

host = overlay.load("loom510_host", overlay.PREV / "preview.py")
FRAMES = ("01-launcher", "02-settings", "03-running", "04-passed", "05-failed",
          "06-motion-on", "07-dialog", "08-dismissed")


def preview(out, base, stock, files, entry, workload):
    baseline = overlay.previous_entry()
    out.mkdir(mode=0o700)
    with TemporaryDirectory(prefix="loom-512-host-") as temp:
        work = Path(temp)
        manifest = "runtime-assets/SYSTEM-ASSETS.json"
        pins = json.loads(stock.pinned(base / manifest, stock.SOURCES[manifest]))["files"]
        assets = work / "assets"
        for name in stock.ASSETS | {"core/resources.lua", "core/service_runner.lua",
                                    "core/timers.lua", "api/timer.lua"}:
            target = assets / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(stock.pinned(base / "runtime-assets" / name, pins[name]["sha256"]))
        (work / "entry.lua").write_bytes(entry)
        (work / "workload.lua").write_bytes(workload)
        binary = host.compile_host(work, base, files)
        for case in ("success", "failure", "native", "event_failure", "app"):
            host.run(binary, overlay.CAND / "preview.lua", assets, work / "entry.lua",
                     work / "workload.lua", work, case, overlay.ROOT)

        for version, source in (("511", baseline), ("512", entry)):
            (work / "entry.lua").write_bytes(source)
            host.run(binary, overlay.CAND / "stability.lua", assets, work / "entry.lua",
                     work / "workload.lua", work, version)
            for page in ("settings", "home"):
                # Exclude the system bar. Compare each 20 ms sample to the settled frame.
                samples = [(work / f"{version}-{page}-{i}.ppm").read_bytes()[-456*480*3:]
                           for i in range(7)]
                def panel_top(frame):
                    return next(y for y in range(78, 140)
                                if frame[(y * 480 + 200) * 3] != 0)
                offsets = [panel_top(f) - panel_top(samples[-1]) for f in samples]
                changed = [i*20 for i, frame in enumerate(samples) if frame != samples[-1]]
                if bool(changed) != (version == "511") or offsets[0] != (8 if version == "511" else 0):
                    raise ValueError(f"{version} {page}: unexpected movement at {changed} ms")
                print(f"PASS {version} {page}: y offsets {offsets} px; changed at {changed} ms", flush=True)

        frames = {}
        for name in FRAMES:
            data = (work / (name + ".ppm")).read_bytes()
            header = b"P6\n480 480\n255\n"
            if not data.startswith(header) or len(data) != len(header) + 480 * 480 * 3:
                raise ValueError(f"invalid frame: {name}")
            rows = [data[i:i+1440] for i in range(len(header), len(data), 1440)]
            frames[name] = rows
            host.png(out / (name + ".png"), rows)
        if (frames["02-settings"] == frames["06-motion-on"]
                or frames["07-dialog"] == frames["02-settings"]
                or frames["08-dismissed"] != frames["02-settings"]):
            raise ValueError("switch or modal did not change/restore the rendered page")
        montage = []
        for left, right in (("01-launcher", "04-passed"), ("02-settings", "07-dialog")):
            if montage:
                montage += [bytes([40]) * (974 * 3)] * 14
            montage += [a + bytes([40]) * 42 + b for a, b in zip(frames[left], frames[right])]
        host.png(out / "overview.png", montage)
        print("PASS UI Kit: eight RGB565 frames, switch, modal, App and IDEA", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    preview(parser.parse_args().destination.resolve(), *overlay.patches())
