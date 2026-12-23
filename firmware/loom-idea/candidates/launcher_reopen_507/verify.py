"""One isolated host regression and S31 ELF link; no package or device I/O."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory

import overlay


def run(*args, **kw):
    return subprocess.run([str(arg) for arg in args], check=True, timeout=35, **kw)


def compile_db(base, stock):
    db = "build/compile_commands.json"
    return json.loads(stock.pinned(base / db, stock.SOURCES[db]))


def save(work, name, data):
    path = work / name
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode())
    return path


def host(work, base, stock, files):
    for name, data in files.items():
        save(work, name, data)
    # The SDK transport/ABI headers are real; display/session primitives are
    # faked below these generated production seams.
    src, = (row for row in compile_db(base, stock) if row["file"] == str(base / overlay.MAIN))
    includes = [Path(arg[2:]) for arg in shlex.split(src["command"]) if arg.startswith("-I")]
    iris, = {p for p in includes if (p / "esp_iris.h").is_file()}
    common, = {p for p in includes if (p / "esp_err.h").is_file()}
    config = base / "build/config"
    stack, = re.findall(r"^#define CONFIG_LUA_MAXSTACK ([1-9][0-9]*)$",
                        (config / "sdkconfig.h").read_text(), re.M)
    lua = base / "vendor/loom_frozen_components/georgik__lua"
    stubs = work / "stubs"
    for name, data in {
        "lvgl.h": "#pragma once\ntypedef struct lv_display_t lv_display_t;\n"
                  "typedef struct lv_obj_t lv_obj_t;\n",
        "display_service.h": '#pragma once\n#include "lvgl.h"\n#include "esp_err.h"\n'
                             '#include <stdbool.h>\ntypedef void *display_service_session_handle_t;\n'
                             'typedef struct { bool touch_available; } display_service_info_t;\n',
        "esp_lv_adapter.h": "",
        "loom_diag_present.h": "",
        "esp_ota_ops.h": """#pragma once
typedef int esp_partition_t;
typedef enum { ESP_OTA_IMG_PENDING_VERIFY } esp_ota_img_states_t;
static const esp_partition_t *esp_ota_get_running_partition(void);
static esp_err_t esp_ota_get_state_partition(const esp_partition_t *, esp_ota_img_states_t *);
""",
    }.items():
        save(stubs, name, data)
    # Make the actual frozen SYSTEM package available to the runner; no
    # replacement UI entry and no direct load of the workspace Runtime.
    source = []
    for i, name in enumerate(sorted(stock.ASSETS)):
        data = (base / "runtime-assets" / name).read_bytes()
        source.append(f'static const unsigned char asset{i}[] = {{' +
                      ','.join(f'0x{b:02x}' for b in data) + '};')
    source.append('static const struct { const char *path; const unsigned char *data; size_t size; } host_assets[] = {')
    source.extend(f'{{"/system/{name}", asset{i}, sizeof(asset{i})}},'
                  for i, name in enumerate(sorted(stock.ASSETS)))
    save(work, "host_assets.inc", "\n".join([*source, "};\n"]))
    headers = [stubs, work, work / "main", work / overlay.DISPLAY, work / overlay.DISPLAY / "include",
               base / overlay.DISPLAY / "include", work / overlay.ADAPTER / "include",
               base / overlay.ADAPTER / "include", work / overlay.ADAPTER / "src/display",
               base / "components/loom_control/include", base / "components/loom_system_assets/include",
               work / stock.LUA_MOD, lua / "include", lua / "lua", iris, common, config]
    binary = work / "reopen"
    run("/usr/bin/clang", "-std=c11", "-O1", "-DMAKE_LIB", f"-DCONFIG_LUA_MAXSTACK={stack}",
        "-fsanitize=address,undefined", *(f"-I{path}" for path in headers),
        lua / "lua/onelua.c", overlay.CAND / "test_reopen.c", "-o", binary)
    for case in ("cycle", "stale", "wrong_home", "lost_lease", "failed_release"):
        run(binary, case, stock.CAND / "fixture_widgets.lua")


def link(work, base, stock, files):
    previous = overlay.CAND.with_name("launcher_autostart_504")
    cached = sys.modules.pop("overlay")
    sys.path.insert(0, str(previous))
    try:
        spec = importlib.util.spec_from_file_location("loom_504_link", previous / "verify.py")
        prior = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(prior)
    finally:
        sys.path.pop(0)
        sys.modules["overlay"] = cached
    prior.link(work, stock, files)
    image = work / "s31" / prior.ELF
    main, = (row for row in compile_db(base, stock) if row["file"] == str(base / overlay.MAIN))
    objdump = Path(shlex.split(main["command"])[0]).with_name("riscv32-esp-elf-objdump")
    for caller, callees in {
        "app_main": ("loom_platform_poll_launcher",),
        "loom_platform_poll_launcher": ("loom_display_take_home_open", "loom507_claim_open", "platform_run_launcher"),
        "platform_run_launcher": ("loom_launcher_run_once",),
        "loom_display_launcher_begin": ("loom_diag_home_depart_locked", "loom_diag_home_retire_locked"),
    }.items():
        assembly = run(objdump, f"--disassemble={caller}", image, text=True, capture_output=True).stdout
        for callee in callees:
            if not re.search(rf"<{callee}(?:\.[^>]*)?>", assembly):
                raise ValueError(f"missing S31 call edge {caller} -> {callee}")
    print("PASS S31 owner → reopen arbiter → fresh runner; handoff uses current Home proof")
    return sha256(image.read_bytes()).hexdigest()


def main(args):
    if args not in (["host"], ["link"]):
        raise SystemExit("usage: verify.py host | link")
    base, stock, files = overlay.patches()
    if args == ["link"]:
        with TemporaryDirectory(prefix="loom-507-s31-") as temp:
            link(Path(temp), base, stock, files)
    with TemporaryDirectory(prefix="loom-507-host-") as temp:
        host(Path(temp), base, stock, files)
    if overlay.patches()[2] != files:
        raise ValueError("generated sources changed during verification")
    print("PASS 507 bounded 506 delta; no flash image or device I/O")


if __name__ == "__main__":
    main(sys.argv[1:])
