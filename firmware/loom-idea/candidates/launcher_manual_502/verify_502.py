"""Incremental S31 final link using copies of only the changed archives."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile

import overlay

ELF = "loom_idea_display_compile.elf"
BUILD = overlay.BASE / "build"
NINJA = overlay.BASE.parents[2] / ".build-cache/idf-tools/tools/ninja/1.12.1/ninja"
MACHINE = b"\xf3\x00"


def run(artifact):
    stock, changes = overlay.patches()
    db = "build/compile_commands.json"
    entries = {row["file"]: row for row in json.loads(stock.pinned(overlay.BASE / db, stock.SOURCES[db]))}
    plan = {
        "main/main.c": "main/libmain.a",
        stock.PLATFORM: "main/libmain.a",
        stock.RUNTIME: "lua_module_lvgl/liblua_module_lvgl.a",
        overlay.LUA_FONT: "lua_module_lvgl/liblua_module_lvgl.a",
        "components/loom_display/loom_display.c": "loom_display/libloom_display.a",
        "components/esp_lvgl_present/src/display/lvgl_present_display.c": "esp_lvgl_present/libesp_lvgl_present.a",
        overlay.FONT: "lvgl__lvgl/liblvgl__lvgl.a",
    }
    cmd = subprocess.check_output([str(NINJA), "-t", "commands", "-s", ELF], cwd=BUILD,
                                  text=True, timeout=8).strip()
    sections = cmd.split(" && ", 2)
    if len(sections) != 3 or sections[0] != ":" or "check_ioctl_overlap.py" not in sections[2]:
        raise ValueError("unexpected S31 link command")
    link = shlex.split(sections[1])
    linker = Path(link[0])
    if linker.name != "riscv32-esp-elf-g++":
        raise ValueError("unexpected S31 linker")
    ar = linker.with_name("riscv32-esp-elf-ar")
    nm = linker.with_name("riscv32-esp-elf-nm")
    with tempfile.TemporaryDirectory(prefix="loom-manual-502-") as directory:
        work = Path(directory)
        for name, blob in changes.items():
            target = work / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(blob)

        def compile_one(name):
            original = overlay.BASE / name
            row = entries[str(original)]
            argv = shlex.split(row["command"])
            if argv[-4] != "-o" or argv[-2:] != ["-c", str(original)] or Path(row["directory"]) != BUILD:
                raise ValueError(f"unexpected compile entry: {name}")
            obj = work / Path(argv[-3]).name
            source = original if name == overlay.FONT else work / name
            extra = ["-DLV_FONT_MONTSERRAT_36=1"] if name == overlay.FONT else []
            dirs = (work / "components/loom_display/include", work / "components/esp_lvgl_present/include",
                    work / stock.LUA_MOD, original.parent)
            subprocess.run([*argv[:-4], *extra, *[part for d in dirs for part in ("-iquote", str(d))],
                            "-o", str(obj), "-c", str(source)], cwd=BUILD, check=True, timeout=24)
            if obj.read_bytes()[18:20] != MACHINE:
                raise ValueError(f"not an S31 object: {name}")
            print(f"PASS S31 object {original.name}", flush=True)
            return obj

        with ThreadPoolExecutor(max_workers=3) as pool:
            objects = list(pool.map(compile_one, plan))
        libraries = {}
        for lib, obj in zip(plan.values(), objects):
            libraries.setdefault("esp-idf/" + lib, []).append(obj)
        for lib, items in libraries.items():
            dst = work / Path(lib).name
            shutil.copyfile(BUILD / lib, dst)
            members = subprocess.check_output([str(ar), "t", str(dst)], text=True, timeout=8).splitlines()
            if any(members.count(obj.name) != 1 for obj in items):
                raise ValueError(f"archive object identity mismatch: {lib}")
            subprocess.run([str(ar), "r", str(dst), *map(str, items)], check=True, timeout=8)
            if lib not in link:
                raise ValueError(f"archive unused: {lib}")
            link = [str(dst) if arg == lib else arg for arg in link]
        link[link.index("-o") + 1] = str(work / ELF)
        map_file = work / "502.map"
        maps = [i for i, arg in enumerate(link) if arg.startswith("-Wl,--Map=")]
        if len(maps) != 1:
            raise ValueError("unexpected link map option")
        link[maps[0]] = f"-Wl,--Map={map_file}"
        # Run the exact linker with only output paths and five archive copies
        # replaced. No Ninja build, bootloader, binary conversion, flash or OTA.
        receipt = subprocess.run(link, cwd=BUILD, timeout=40)
        if receipt.returncode:
            raise RuntimeError(f"S31 application link failed: exit {receipt.returncode}")
        elf = work / ELF
        data = elf.read_bytes()
        if data[:6] != b"\x7fELF\x01\x01" or data[18:20] != MACHINE or data[16:18] != b"\x02\x00":
            raise ValueError("expected executable S31 ELF")
        found = set(re.findall(r"^[a-fA-F0-9]+\s+\w\s+(\w+)$", subprocess.check_output(
            [str(nm), "--defined-only", str(elf)], text=True, timeout=8), flags=re.M))
        symbols = {"loom_platform_poll_manual_launcher", "loom_launcher_run_once", "loom_open_clicked",
                   "loom_display_launcher_finish", "lv_font_montserrat_36", "loom_diag_home_poll",
                   "lua_lvgl_apply_default_font_locked"}
        if not symbols <= found:
            raise ValueError(f"linked symbols missing: {sorted(symbols - found)}")
        print("PASS S31 ELF link: local button, Launcher, Home receipt, 36 px font", flush=True)
        fixture = work / "manual_gate"
        subprocess.run(["/usr/bin/clang", "-std=c11", "-Werror", str(overlay.PREVIOUS / "test_manual.c"),
                        "-o", str(fixture)], check=True, timeout=12)
        subprocess.run([str(fixture)], check=True, timeout=8)
        print("PASS manual gate: one queued click, no arm/run on boot or repeat", flush=True)
        if overlay.patches()[1] != changes:
            raise ValueError("overlay changed during verification")
        with artifact.open("xb") as dest:
            dest.write(data)
    return dict(objects=list(plan), symbols=sorted(symbols), elf_bytes=len(data),
                elf_sha256=sha256(data).hexdigest(), linked=True, gate_passed=True)
