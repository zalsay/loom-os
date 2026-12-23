"""Exercise the generated workload/entry once per case and link a temporary S31 ELF."""
import importlib.util
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory

import overlay


def host(work, base, stock, files):
    include_names = {overlay.ENTRY, overlay.HEADER, overlay.CONTROL, overlay.LUA_CONTROL}
    for name in include_names:
        (work / Path(name).name).write_bytes(files[name])
    runner = files[overlay.RUNNER]
    _, searcher = runner.split(b"static int lua_launcher_system_search(", 1)
    part, execute = searcher.split(b"static int lua_launcher_execute(", 1)
    execution, _ = execute.split(b"static esp_err_t launcher_native_release(", 1)
    (work / "runner_extract.inc").write_bytes(b"static int lua_launcher_system_search(" + part)
    (work / "execute_extract.inc").write_bytes(b"static int lua_launcher_execute(" + execution)

    roots = sorted(stock.ASSETS | {name.replace(".", "/") + ".lua" for name in overlay.MODULES})
    manifest = json.loads(stock.pinned(base / "runtime-assets/SYSTEM-ASSETS.json",
                                       stock.SOURCES["runtime-assets/SYSTEM-ASSETS.json"]))["files"]
    lines = []
    for i, name in enumerate(roots):
        lines.append(overlay.array(f"asset{i}", stock.pinned(base / "runtime-assets" / name,
                                                            manifest[name]["sha256"])).decode())
    lines.append("static const struct { const char *path; const unsigned char *data; size_t size; } host_assets[] = {")
    lines.extend(f'    {{"/system/{name}", asset{i}, sizeof(asset{i})}},' for i, name in enumerate(roots))
    (work / "host_assets.inc").write_text("\n".join([*lines, "};\n"]))

    prior = load_507_verifier()
    source, = (row for row in prior.compile_db(base, stock) if row["file"] == str(base / "main/main.c"))
    includes = [Path(arg[2:]) for arg in shlex.split(source["command"]) if arg.startswith("-I")]
    iris, = {path for path in includes if (path / "esp_iris.h").is_file()}
    common, = {path for path in includes if (path / "esp_err.h").is_file()}
    config = base / "build/config"
    stack, = re.findall(r"^#define CONFIG_LUA_MAXSTACK ([1-9][0-9]*)$", (config / "sdkconfig.h").read_text(), re.M)
    lua = base / "vendor/loom_frozen_components/georgik__lua"
    binary = work / "workload"
    headers = (work, lua / "include", lua / "lua", iris, common, config,
               base / "components/loom_system_assets/include")
    subprocess.run(["/usr/bin/clang", "-std=c11", "-O1", "-DMAKE_LIB", f"-DCONFIG_LUA_MAXSTACK={stack}",
                    "-fsanitize=address,undefined", *(f"-I{p}" for p in headers),
                    str(lua / "lua/onelua.c"), str(overlay.CAND / "test_workload.c"), "-o", str(binary)],
                   check=True, timeout=25)
    for case in ("local-touch", "usb", "missing-timer-module"):
        subprocess.run([binary, case, overlay.CAND / "fixture.lua"], check=True, timeout=5)


def load_507_verifier():
    # Its functions reference the 507 module-level `overlay`, not ours.
    previous = sys.modules.pop("overlay")
    sys.path.insert(0, str(overlay.PREV))
    try:
        spec = importlib.util.spec_from_file_location("sealed_507_verifier_for_508", overlay.PREV / "verify.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.pop(0)
        sys.modules["overlay"] = previous


def main(args):
    if args not in (["check"], ["host"], ["link"]):
        raise SystemExit("usage: verify.py check | host | link")
    base, stock, files = overlay.patches()
    if args == ["check"]:
        print("PASS 507 sealed source vector and pinned 508 Runtime asset inputs")
        return
    with TemporaryDirectory(prefix="loom-508-") as directory:
        work = Path(directory)
        host(work, base, stock, files)
        if args == ["link"]:
            load_507_verifier().link(work, base, stock, files)
    if files != overlay.patches()[2]:
        raise ValueError("generated sources changed during verification")
    print("PASS 508 fixed owner workload; no package, restart, or device I/O", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
