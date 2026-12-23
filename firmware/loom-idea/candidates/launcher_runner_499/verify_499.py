"""Two new target objects and one forkless real-Lua integration harness."""
from hashlib import sha256
import json
from pathlib import Path
import shlex
import subprocess
import tempfile

import overlay

DB = "build/compile_commands.json"
VENDOR = overlay.BASE / "vendor/loom_frozen_components/georgik__lua"
LVGL = overlay.BASE / "components/esp_lvgl_present/include"
CONTROL = overlay.BASE / "components/loom_control/include"
ASSET_INCLUDE = overlay.BASE / "components/loom_system_assets/include"
OWNER_INCLUDE = "components/loom_display/include"


def bytes_array(name, data):
    rows = [", ".join(f"0x{v:02x}" for v in data[i:i + 16]) for i in range(0, len(data), 16)]
    return f"static const unsigned char {name}[] = {{\n" + ",\n".join(rows) + "\n};\n"


def run():
    changes = overlay.patches()
    entries = json.loads(overlay.pinned(overlay.BASE / DB, overlay.SOURCES[DB]))
    with tempfile.TemporaryDirectory(prefix="loom-runner-499-") as temporary:
        work = Path(temporary)
        for name, data in changes.items():
            path = work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

        objects = {}
        for name in (overlay.PLATFORM, overlay.RUNTIME):
            original = overlay.BASE / name
            entry, = [entry for entry in entries if entry["file"] == str(original)]
            argv = shlex.split(entry["command"])
            if argv[-4] != "-o" or argv[-2:] != ["-c", str(original)]:
                raise ValueError("unexpected target compile command")
            obj = work / (original.stem + ".o")
            subprocess.run([*argv[:-4], "-iquote", str(original.parent),
                            "-I", str(work / OWNER_INCLUDE), "-I", str(work / overlay.LUA_MOD),
                            "-o", str(obj), "-c", str(work / name)],
                           cwd=entry["directory"], check=True, timeout=16)
            raw = obj.read_bytes()
            if raw[:6] != b"\x7fELF\x01\x01" or raw[18:20] != b"\xf3\0":
                raise ValueError("unexpected S31 object format")
            objects[name] = dict(bytes=len(raw), sha256=sha256(raw).hexdigest())
            print(f"PASS S31 object {name} {objects[name]['sha256']}", flush=True)

        rows = []
        fixture = bytes_array("widget_source", (overlay.CAND / "fixture_widgets.lua").read_bytes())
        for i, name in enumerate(sorted(overlay.ASSETS)):
            source = (overlay.BASE / "runtime-assets" / name).read_bytes()
            fixture += bytes_array(f"asset{i}", source)
            rows.append(f'{{"/system/{name}", asset{i}, sizeof(asset{i})}}')
        fixture += ("static const struct { const char *path; const unsigned char *data; size_t size; }"
                    " host_assets[] = {\n" + ",\n".join(rows) + "\n};\n")
        (work / "host_assets.inc").write_text(fixture)
        (work / "display_service.h").write_text(
            "#pragma once\n#include <stdbool.h>\n"
            "typedef int esp_err_t;\n"
            "enum { ESP_OK, ESP_ERR_INVALID_ARG, ESP_ERR_INVALID_STATE, ESP_ERR_TIMEOUT, ESP_ERR_NO_MEM };\n"
            "typedef void *display_service_session_handle_t;\n"
            "typedef struct lv_display_t lv_display_t;\ntypedef struct lv_obj_t lv_obj_t;\n"
            "typedef struct { bool touch_available; } display_service_info_t;\n")

        binary = work / "launcher_host"
        include = (work, work / OWNER_INCLUDE, work / "main", work / overlay.LUA_MOD,
                   LVGL, CONTROL, ASSET_INCLUDE, VENDOR / "lua", VENDOR / "include")
        subprocess.run(["/usr/bin/clang", "-std=c11", "-O1", "-DMAKE_LIB", "-DCONFIG_LUA_MAXSTACK=100000",
                        *[f"-I{x}" for x in include], str(overlay.CAND / "test_runner.c"),
                        str(VENDOR / "lua/onelua.c"), "-o", str(binary)], check=True, timeout=28)
        result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=15)
        print(result.stdout, end="", flush=True)
        if result.stderr:
            print(result.stderr, end="", flush=True)
        result.check_returncode()
        cases = [line[5:] for line in result.stdout.splitlines() if line.startswith("PASS ")]
        if len(cases) != 7:
            raise ValueError("incomplete integration cases")
        if overlay.patches() != changes:
            raise ValueError("source drift after acceptance")
    return dict(target_objects=objects, cases=cases, linked=False, device_requests=0)
