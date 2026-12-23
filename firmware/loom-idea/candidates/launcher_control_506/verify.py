"""Focused end-to-end host harness and isolated S31 application link."""
from hashlib import sha256
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory

import overlay


def load(name, path):
    spec = overlay.spec_from_file_location(name, path)
    module = overlay.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(*args, **kw):
    return subprocess.run([str(arg) for arg in args], check=True, timeout=28, **kw)


def host(work, base, stock):
    lua = base / "vendor/loom_frozen_components/georgik__lua"
    db = "build/compile_commands.json"
    rows = json.loads(stock.pinned(base / db, stock.SOURCES[db]))
    src, = (row for row in rows if row["file"] == str(base / overlay.MAIN))
    includes = [Path(arg[2:]) for arg in shlex.split(src["command"]) if arg.startswith("-I")]
    iris, = {p for p in includes if (p / "esp_iris.h").is_file()}
    common, = {p for p in includes if (p / "esp_err.h").is_file()}
    config_dir = base / "build/config"
    config = (config_dir / "sdkconfig.h").read_text()
    stack, = re.findall(r"^#define CONFIG_LUA_MAXSTACK ([1-9][0-9]*)$", config, re.M)
    bin = work / "launcher-506-host"
    run("/usr/bin/clang", "-std=c11", "-DMAKE_LIB", f"-DCONFIG_LUA_MAXSTACK={stack}",
        "-I", lua / "include", "-I", lua / "lua", "-I", iris, "-I", common, "-I", config_dir,
        lua / "lua/onelua.c", overlay.CAND / "test_control.c", "-o", bin)
    run(bin, overlay.CAND / "fixture.lua", overlay.CAND / "entry.lua", base / "runtime-assets")


def link_module():
    previous = overlay.CAND.with_name("launcher_autostart_504")
    verify = previous / "verify.py"
    sys.path.insert(0, str(previous))
    # 504 verify imports its own overlay (the current candidate has the same
    # Python module name). Avoid substituting 506 for that sealed dependency.
    current = sys.modules.pop("overlay")
    try:
        return load("sealed_504_link_for_506", verify)
    finally:
        sys.path.pop(0)
        sys.modules["overlay"] = current


def sources():
    _, _, old = overlay.baseline()
    base, stock, files = overlay.patches()
    diff = {name for name in old.keys() | files.keys() if old.get(name) != files.get(name)}
    expected = {overlay.MAIN, overlay.RUNNER, overlay.ENTRY, *("main/" + name for name in overlay.EXTRA)}
    if diff != expected:
        raise ValueError(f"unexpected overlay scope: {diff}")
    return base, stock, files


def check_linked(verify, work, base, stock):
    image = work / "s31" / verify.ELF
    db = "build/compile_commands.json"
    rows = json.loads(stock.pinned(base / db, stock.SOURCES[db]))
    main, = (row for row in rows if row["file"] == str(base / overlay.MAIN))
    objdump = Path(shlex.split(main["command"])[0]).with_name("riscv32-esp-elf-objdump")
    elf = run(objdump, "-t", image, text=True, capture_output=True).stdout
    for symbol in ("loom506_rpc", "loom506_take", "loom506_publish", "loom506_finish",
                   "loom506_lua_open", "loom_launcher_entry_506"):
        if not any(line.split()[-1:] == [symbol] for line in elf.splitlines()):
            raise ValueError(f"new control path missing from linked ELF: {symbol}")
    print("PASS linked S31 Launcher control, owner bridge and embedded entry", flush=True)
    return image


def main():
    if sys.argv[1:] not in (["host"], ["link"]):
        raise SystemExit("host | link")
    base, stock, files = sources()
    with TemporaryDirectory(prefix="loom-launcher-506-") as directory:
        work = Path(directory)
        host(work, base, stock)
        if sys.argv[1:] == ["link"]:
            verify = link_module()
            verify.link(work, stock, files)
            check_linked(verify, work, base, stock)
    if sources()[2] != files:
        raise ValueError("generated sources changed during validation")
    print("PASS 506 bounded 505 delta; no device I/O", flush=True)


if __name__ == "__main__":
    main()
