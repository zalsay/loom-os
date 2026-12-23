"""Focused next acceptance: one changed S31 object, one real-Lua process."""
from hashlib import sha256
import json
from pathlib import Path
import shlex
import subprocess
import tempfile

import overlay


def array(name, data):
    rows = [", ".join(f"{value:#04x}" for value in data[i:i+16]) for i in range(0, len(data), 16)]
    return f"static const unsigned char {name}[] = {{\n" + ",\n".join(rows) + "\n};\n"


def run():
    seed, changes, host, widgets = overlay.inputs()
    base = seed.BASE
    vendor = base / "vendor/loom_frozen_components/georgik__lua"
    database = "build/compile_commands.json"
    entries = json.loads(seed.pinned(base / database, seed.SOURCES[database]))
    original = base / seed.PLATFORM
    entry, = [row for row in entries if row["file"] == str(original)]
    argv = shlex.split(entry["command"])
    if argv[-4] != "-o" or argv[-2:] != ["-c", str(original)]:
        raise ValueError("unexpected target compile command")
    with tempfile.TemporaryDirectory(prefix="loom-runner-500-") as temporary:
        work = Path(temporary)
        for name, data in changes.items():
            path = work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        mod = work / seed.LUA_MOD
        owner = work / "components/loom_display/include"
        obj = work / "platform.o"
        subprocess.run([*argv[:-4], "-iquote", str(original.parent), "-I", str(owner), "-I", str(mod),
                        "-o", str(obj), "-c", str(work / seed.PLATFORM)],
                       cwd=entry["directory"], check=True, timeout=16)
        raw = obj.read_bytes()
        if raw[:6] != b"\x7fELF\x01\x01" or raw[18:20] != b"\xf3\0":
            raise ValueError("unexpected S31 object format")
        target = dict(path=seed.PLATFORM, bytes=len(raw), sha256=sha256(raw).hexdigest())
        print(f"PASS S31 object {seed.PLATFORM} {target['sha256']}", flush=True)

        manifest_name = "runtime-assets/SYSTEM-ASSETS.json"
        manifest = json.loads(seed.pinned(base / manifest_name, seed.SOURCES[manifest_name]))["files"]
        generated, rows = [array("widget_source", widgets)], []
        for i, name in enumerate(sorted(seed.ASSETS)):
            data = seed.pinned(base / "runtime-assets" / name, manifest[name]["sha256"])
            if data.startswith(b"\xef\xbb\xbf") != (name == "core/navigation.lua"):
                raise ValueError("regression fixture must include the exact BOM-bearing navigation asset")
            generated.append(array(f"asset{i}", data))
            rows.append(f'{{"/system/{name}", asset{i}, sizeof(asset{i})}}')
        generated.append("static const struct { const char *path; const unsigned char *data; size_t size; }"
                         " host_assets[] = {\n" + ",\n".join(rows) + "\n};\n")
        (work / "host_assets.inc").write_text("".join(generated))
        (work / "display_service.h").write_text(
            "#pragma once\n#include <stdbool.h>\n"
            "typedef int esp_err_t;\n"
            "enum { ESP_OK, ESP_ERR_INVALID_ARG, ESP_ERR_INVALID_STATE, ESP_ERR_TIMEOUT, ESP_ERR_NO_MEM };\n"
            "typedef void *display_service_session_handle_t;\n"
            "typedef struct lv_display_t lv_display_t;\ntypedef struct lv_obj_t lv_obj_t;\n"
            "typedef struct { bool touch_available; } display_service_info_t;\n")
        test = work / "test_runner.c"
        test.write_bytes(host)
        binary = work / "launcher_host"
        includes = (work, owner, work / "main", mod, vendor / "lua", vendor / "include",
                    *(base / "components" / part / "include"
                      for part in ("esp_lvgl_present", "loom_control", "loom_system_assets")))
        subprocess.run(["/usr/bin/clang", "-std=c11", "-O1", "-DMAKE_LIB", "-DCONFIG_LUA_MAXSTACK=100000",
                        *[f"-I{x}" for x in includes], str(test), str(vendor / "lua/onelua.c"),
                        "-o", str(binary)], check=True, timeout=24)
        try:
            receipt = subprocess.run([str(binary)], capture_output=True, text=True, timeout=12)
        except subprocess.TimeoutExpired as exc:
            if exc.stderr:
                print(exc.stderr.decode(errors="replace"), end="", flush=True)
            raise
        print(receipt.stderr, end="", flush=True)
        print(receipt.stdout, end="", flush=True)
        receipt.check_returncode()
        cases = [line[5:] for line in receipt.stdout.splitlines() if line.startswith("PASS ")]
        if len(cases) != 7 or overlay.inputs()[1:] != (changes, host, widgets):
            raise ValueError("incomplete receipt or source drift")
    return dict(target_object=target, cases=cases, host_exit=0, linked=False, device_requests=0)
