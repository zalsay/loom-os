"""Test frozen Lua assets and optionally link a disposable S31 ELF."""
import importlib.util
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory

import overlay


def run(*args, timeout=30, **kwargs):
    return subprocess.run([str(arg) for arg in args], check=True, timeout=timeout, **kwargs)


def host(work, base, stock, entry, workload):
    lua = base / "vendor/loom_frozen_components/georgik__lua"
    config = (base / "build/config/sdkconfig.h").read_text()
    stack, = re.findall(r"^#define CONFIG_LUA_MAXSTACK ([1-9][0-9]*)$", config, re.M)
    binary = work / "lua"
    run("/usr/bin/clang", "-O1", "-std=c11", "-fsanitize=address,undefined",
        f"-DCONFIG_LUA_MAXSTACK={stack}", "-I" + str(lua / "include"), lua / "lua/onelua.c", "-o", binary)
    assets = work / "assets"
    previous = overlay.load()
    manifest_name = "runtime-assets/SYSTEM-ASSETS.json"
    manifest = json.loads(stock.pinned(base / manifest_name, stock.SOURCES[manifest_name]))["files"]
    for name in stock.ASSETS | {m.replace(".", "/") + ".lua" for m in previous.MODULES}:
        target = assets / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(stock.pinned(base / "runtime-assets" / name, manifest[name]["sha256"]))
    entry_path, workload_path = work / "entry.lua", work / "workload.lua"
    entry_path.write_bytes(entry)
    workload_path.write_bytes(workload)
    for case in ("workload", "failure", "entry", "entry_fail", "event_failure"):
        run(binary, overlay.CAND / "fixture.lua", assets, entry_path, workload_path, case, timeout=4)


def link(work, base, stock, files):
    prior = overlay.CAND.with_name("launcher_autostart_504")
    current = sys.modules.pop("overlay")
    sys.path.insert(0, str(prior))
    try:
        spec = importlib.util.spec_from_file_location("loom509_s31_verifier", prior / "verify.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.link(work, stock, files)
        db = "build/compile_commands.json"
        rows = json.loads(stock.pinned(base / db, stock.SOURCES[db]))
        source, = (row for row in rows if row["file"] == str(base / stock.PLATFORM))
        objdump = Path(shlex.split(source["command"])[0]).with_name("riscv32-esp-elf-objdump")
        assembly = run(objdump, "--disassemble=loom509_lua_monotonic_ms", work / "s31" / module.ELF,
                       text=True, capture_output=True).stdout
        if "<loom509_lua_monotonic_ms>:" not in assembly or "<esp_timer_get_time>" not in assembly:
            raise ValueError("linked Lua clock must call the native monotonic timer")
        print("PASS S31 Launcher clock -> esp_timer_get_time")
    finally:
        sys.path.pop(0)
        sys.modules["overlay"] = current


def main():
    if sys.argv[1:] not in (["host"], ["link"]):
        raise SystemExit("usage: verify.py host | link")
    base, stock, files, entry, workload = overlay.patches()
    with TemporaryDirectory(prefix="loom-509-") as temp:
        work = Path(temp)
        host(work, base, stock, entry, workload)
        if sys.argv[1] == "link":
            link(work, base, stock, files)
    if files != overlay.patches()[2]:
        raise ValueError("generated sources changed during verification")
    print("PASS 509 fixed monotonic Runtime workload; no package, install, or device I/O")


if __name__ == "__main__":
    main()
