"""Render and test the IDEA Lua entry with native host LVGL (no browser or device)."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import struct
import subprocess
from tempfile import TemporaryDirectory
import zlib

import overlay

VENDOR = "vendor/loom_frozen_components"
FRAMES = ("01-launcher", "02-settings", "03-running", "04-passed", "05-failed")


def run(*args, **kwargs):
    subprocess.run([str(arg) for arg in args], timeout=45, check=True, **kwargs)


def compile_host(work, base, files):
    lvgl = base / VENDOR / "lvgl__lvgl"
    lua = base / VENDOR / "georgik__lua"
    config = (base / "build/config/sdkconfig.h").read_text()
    stack, = re.findall(r"^#define CONFIG_LUA_MAXSTACK ([1-9][0-9]*)$", config, re.M)
    style = work / "preview_font.c"
    section = files[overlay.FONT].split(b"/* Two compiled Latin sizes:", 1)[1]
    style.write_bytes(b'#include "lua.h"\n#include "lvgl.h"\n/* Two compiled Latin sizes:' +
                      section.split(b"static int lua_lvgl_font_load_disabled", 1)[0])
    sources = [p for p in sorted((lvgl / "src").rglob("*.c"))
               if p.name != "lv_font_montserrat_24.c"]  # compiled by preview_font.c
    sources += [style, lua / "lua/onelua.c", overlay.CAND / "preview.c"]
    flags = ("/usr/bin/clang", "-std=c11", "-O0", "-DLV_CONF_SKIP=1", "-DLV_COLOR_DEPTH=16",
             "-DLV_DPI_DEF=130", "-DLV_MEM_SIZE=1048576", "-DLV_FONT_MONTSERRAT_36=1",
             "-DMAKE_LIB", f"-DCONFIG_LUA_MAXSTACK={stack}", "-I", lvgl,
             "-I", lua / "lua", "-I", lua / "include")

    def compile_one(item):
        i, source = item
        obj = work / f"{i}.o"
        run(*flags, "-c", source, "-o", obj)
        return obj

    # Small disposable objects, limited jobs; never edits the firmware cache.
    with ThreadPoolExecutor(max_workers=6) as pool:
        objects = list(pool.map(compile_one, enumerate(sources)))
    binary = work / "preview"
    run("/usr/bin/clang", *objects, "-o", binary)
    return binary


def png(path, rows):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", len(rows[0]) // 3, len(rows), 8, 2, 0, 0, 0)
    data = zlib.compress(b"".join(b"\0" + row for row in rows))
    with path.open("xb") as fp:
        fp.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", data) + chunk(b"IEND", b""))


def preview(out, base, stock, files, entry, workload):
    with TemporaryDirectory(prefix="loom-510-preview-") as temp:
        work = Path(temp)
        manifest_name = "runtime-assets/SYSTEM-ASSETS.json"
        manifest = json.loads(stock.pinned(base / manifest_name, stock.SOURCES[manifest_name]))["files"]
        assets = work / "assets"
        modules = ("core.resources", "core.service_runner", "core.timers", "api.timer")
        for name in stock.ASSETS | {m.replace(".", "/") + ".lua" for m in modules}:
            target = assets / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(stock.pinned(base / "runtime-assets" / name, manifest[name]["sha256"]))
        entry_path, workload_path = work / "entry.lua", work / "workload.lua"
        entry_path.write_bytes(entry)
        workload_path.write_bytes(workload)
        binary = compile_host(work, base, files)
        for case in ("success", "failure", "native", "event_failure"):
            run(binary, overlay.CAND / "preview.lua", assets, entry_path, workload_path, work, case)
        frame_rows = {}
        for name in FRAMES:
            header = b"P6\n480 480\n255\n"
            raw = (work / (name + ".ppm")).read_bytes()
            if not raw.startswith(header) or len(raw) != len(header) + 480 * 480 * 3:
                raise ValueError(f"invalid preview frame: {name}")
            rows = [raw[i:i + 1440] for i in range(len(header), len(raw), 1440)]
            png(out / (name + ".png"), rows)
            frame_rows[name] = rows
        gap = bytes((34, 34, 34)) * 14
        pairs = ((FRAMES[0], FRAMES[3]), (FRAMES[1], FRAMES[2]))
        montage = [left + gap + right for left, right in zip(*(frame_rows[k] for k in pairs[0]))]
        montage += [bytes((34, 34, 34)) * 974] * 14
        montage += [left + gap + right for left, right in zip(*(frame_rows[k] for k in pairs[1]))]
        png(out / "overview.png", montage)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="new directory for the rendered PNGs")
    args = parser.parse_args()
    files = overlay.patches()
    args.destination.mkdir(mode=0o700)
    preview(args.destination.resolve(), *files)
    print("PASS 480x480 RGB565; five captured states, real LVGL hit testing, no device I/O", flush=True)


if __name__ == "__main__":
    main()
