"""One focused host regression and one temporary S31 translation unit."""
import json
from pathlib import Path
import re
import shlex
import subprocess
from tempfile import TemporaryDirectory

import overlay


def section(src, start, end):
    return src[src.index(start):src.index(end)].rstrip() + b"\n"


def run(argv, **kwargs):
    subprocess.run(list(map(str, argv)), check=True, timeout=26, **kwargs)


def host(work, base, stock, files):
    lua = base / "vendor/loom_frozen_components/georgik__lua"
    config = overlay.checked(base / "build/config/sdkconfig.h",
                             "b3c3d5d150f62e577da4c5be986bf1cc9cefa9f2dda00150a575af503f422dfb")
    stack, = re.findall(rb"^#define CONFIG_LUA_MAXSTACK ([1-9][0-9]*)$", config, re.M)
    cap = overlay.checked(base / "third-party/esp-claw/components/claw_capabilities/cap_lua/src/cap_lua_runtime.c",
                          "d66d6054df20b269e4cb8be2658d889831b2d68cd18a1f4fe89f860ff4db54e7")
    events = overlay.checked(base / stock.LUA_MOD / "lua_lvgl_events.c",
                             "d4e7cf81ee178729fa33d318c281da918190964dd2af0422b76b6701bee42a84")
    entry = overlay.PREVIOUS / "entry.lua"
    overlay.checked(entry, "37285b9b2e936d97a12496dbd34352f1f18877fcd1f1c42e4c03c85f32102217")
    (work / "factory.inc").write_bytes(section(files[overlay.RUNNER],
        b"static lua_State *loom_launcher_new_vm(void)", overlay.RUN_DECL))
    (work / "stop.inc").write_bytes(section(cap, b"static void cap_lua_set_exec_ctx(", b"/* cJSON's parser") +
        section(cap, b"bool cap_lua_runtime_stop_requested(", b"bool cap_lua_runtime_request_stop("))
    (work / "events.inc").write_bytes(section(events, b"static int lua_lvgl_drain_events_for(",
                                                     b"static int lua_lvgl_run("))
    binary = work / "vm-regression"
    run(["/usr/bin/clang", "-std=c11", "-DMAKE_LIB", f"-DCONFIG_LUA_MAXSTACK={stack.decode('ascii')}",
         "-I", lua / "include", "-I", lua / "lua",
         "-I", work, lua / "lua/onelua.c", overlay.CAND / "test_vm.c", "-o", binary])
    run([binary, overlay.CAND / "event_fixture.lua", entry])


def s31(work, base, stock, files):
    tree = work / "s31"
    for name, blob in files.items():
        target = tree / name
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(blob)
    db = "build/compile_commands.json"
    rows = json.loads(stock.pinned(base / db, stock.SOURCES[db]))
    source = base / stock.PLATFORM
    row, = (row for row in rows if row["file"] == str(source))
    ota, = (row for row in rows if row["file"].endswith("/app_update/esp_ota_ops.c"))
    argv = shlex.split(row["command"])
    if (Path(argv[0]).name != "riscv32-esp-elf-gcc" or argv[-4] != "-o"
            or argv[-2:] != ["-c", str(source)] or Path(row["directory"]) != base / "build"):
        raise ValueError("unexpected S31 platform compile recipe")
    includes = (tree / "components/loom_display/include", tree / "components/esp_lvgl_present/include",
                tree / stock.LUA_MOD, source.parent, Path(ota["file"]).parent / "include")
    flags = [item for path in includes for item in ("-iquote", path)]
    obj = work / "platform.o"
    run([*argv[:-4], *flags, "-o", obj, "-c", tree / stock.PLATFORM], cwd=base / "build")
    if obj.read_bytes()[:6] != b"\x7fELF\x01\x01" or obj.read_bytes()[16:20] != b"\x01\x00\xf3\x00":
        raise ValueError("wrong temporary S31 object format")
    print("PASS changed S31 platform translation unit (temporary object, no link or flash image)", flush=True)


def main():
    base, _, before = overlay.sealed_504()
    stock, files = overlay.patches()
    changed = {key for key in before.keys() | files.keys() if before.get(key) != files.get(key)}
    if changed != {overlay.RUNNER} or files[overlay.RUNNER].count(b"vm = loom_launcher_new_vm();") != 1:
        raise ValueError("505 must only change the standalone VM constructor")
    print("PASS exactly one generated source changed; 504 inputs preserved", flush=True)
    with TemporaryDirectory(prefix="loom-launcher-505-") as tmp:
        work = Path(tmp)
        host(work, base, stock, files)
        s31(work, base, stock, files)


if __name__ == "__main__":
    main()
