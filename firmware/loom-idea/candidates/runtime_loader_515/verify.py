"""Compile the 515 searcher against the retained real-Lua owner fixture."""
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import sys


CAND = Path(__file__).resolve().parent
ROOT = CAND.parents[3]
sys.path.insert(0, str(ROOT / "firmware/loom-idea/tools"))
import pack_runtime


def load_overlay():
    spec = importlib.util.spec_from_file_location("loom_loader_515_overlay", CAND / "overlay.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def array(name, data):
    rows = [", ".join(f"0x{value:02x}" for value in data[i:i + 16])
            for i in range(0, len(data), 16)]
    return f"static const unsigned char {name}[] = {{\n" + ",\n".join(rows) + "\n};\n"


def run():
    overlay = load_overlay()
    files = overlay.patches()
    base = overlay.load_seed().BASE
    vendor = base / "vendor/loom_frozen_components/georgik__lua"
    with tempfile.TemporaryDirectory(prefix="loom-515-searcher-") as temporary:
        work = Path(temporary)
        for name, data in files.items():
            target = work / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)

        fixture = CAND.with_name("launcher_runner_499") / "fixture_widgets.lua"
        assets = [array("widget_source", fixture.read_bytes())]
        manifest = pack_runtime.collect()["files"]
        rows = []
        for index, name in enumerate(sorted(manifest)):
            assets.append(array(f"asset{index}", (pack_runtime.ROOT / name).read_bytes()))
            rows.append(f'{{"/system/{name}", asset{index}, sizeof(asset{index})}}')
        assets.append(
            "static const struct { const char *path; const unsigned char *data; size_t size; }"
            " host_assets[] = {" + ",".join(rows) + "};\n"
        )
        (work / "host_assets.inc").write_text("".join(assets))
        (work / "display_service.h").write_text(
            "#pragma once\n#include <stdbool.h>\n"
            "typedef int esp_err_t; enum { ESP_OK, ESP_ERR_INVALID_ARG, ESP_ERR_INVALID_STATE, "
            "ESP_ERR_TIMEOUT, ESP_ERR_NO_MEM };\n"
            "typedef void *display_service_session_handle_t; typedef struct lv_display_t lv_display_t; "
            "typedef struct lv_obj_t lv_obj_t; typedef struct { bool touch_available; } display_service_info_t;\n"
        )

        include = [
            work,
            work / "components/loom_display/include",
            work / "main",
            work / "third-party/esp-claw/components/lua_modules/lua_module_lvgl/src",
            base / "components/esp_lvgl_present/include",
            base / "components/loom_control/include",
            base / "components/loom_system_assets/include",
            vendor / "lua",
            vendor / "include",
        ]
        binary = work / "launcher_host"
        runner_source = (CAND.with_name("launcher_runner_499") / "test_runner.c").read_text()
        (work / "test_runner.c").write_text(runner_source)
        subprocess.run([
            "/usr/bin/clang", "-std=c11", "-O1", "-DMAKE_LIB", "-DCONFIG_LUA_MAXSTACK=100000",
            *[f"-I{path}" for path in include],
            str(work / "test_runner.c"),
            str(vendor / "lua/onelua.c"), "-o", str(binary),
        ], check=True, timeout=40)
        result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=20)
        print(result.stdout, end="")
        print(result.stderr, end="")
        result.check_returncode()
        cases = [line[5:] for line in result.stdout.splitlines() if line.startswith("PASS ")]
        if len(cases) != 7:
            raise RuntimeError("incomplete 515 owner receipt")
    print("PASS 515 SYSTEM searcher in 499 owner fixture; device requests: 0")


if __name__ == "__main__":
    run()
