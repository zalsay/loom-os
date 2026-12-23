"""Targeted host checks and S31 application link; never builds a flash image."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
from tempfile import TemporaryDirectory

import overlay

BASE, CAND = overlay.BASE, overlay.CAND
BUILD = BASE / "build"
NINJA = BASE.parents[2] / ".build-cache/idf-tools/tools/ninja/1.12.1/ninja"
ELF = "loom_idea_display_compile.elf"
WRAP = "-Wl,--wrap=esp_ota_mark_app_valid_cancel_rollback"


def run(args, **kw):
    return subprocess.run([str(x) for x in args], check=True, timeout=35, **kw)


def host(work):
    headers = {
        "esp_err.h": "typedef int esp_err_t; enum { ESP_OK, ESP_ERR_INVALID_STATE, ESP_ERR_NOT_SUPPORTED };",
        "esp_iris.h": '#include "esp_err.h"\nesp_err_t esp_iris_mark_healthy(void);',
        "freertos/FreeRTOS.h": "",
        "freertos/task.h": "void *xTaskGetCurrentTaskHandle(void);",
        "sdkconfig.h": "#define CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE 1",
        "esp_ota_ops.h": """typedef int esp_err_t;
typedef struct { int unused; } esp_partition_t;
typedef enum { ESP_OTA_IMG_PENDING_VERIFY, ESP_OTA_IMG_VALID } esp_ota_img_states_t;
static const esp_partition_t *esp_ota_get_running_partition(void);
static esp_err_t esp_ota_get_state_partition(const esp_partition_t *, esp_ota_img_states_t *);""",
    }
    for name, value in headers.items():
        dest = work / name
        dest.parent.mkdir(exist_ok=True, parents=True)
        dest.write_text("#pragma once\n" + value + "\n")
    for source, scenarios in (("test_confirm", [None]), ("test_permit", range(6))):
        binary = work / source
        run(["/usr/bin/clang", "-std=c11", "-Wall", "-Wextra", "-Werror",
             "-I", work, CAND / f"{source}.c", "-o", binary])
        for scenario in scenarios:
            run([binary] if scenario is None else [binary, scenario])
        print(f"PASS {source}", flush=True)


def link(work, stock, changes):
    s31 = work / "s31"
    for name, blob in changes.items():
        target = s31 / name
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(blob)
    plan = {
        "main/main.c": "main",
        "main/loom_diag_ota_deny.c": "main",
        stock.PLATFORM: "main",
        stock.RUNTIME: "lua_module_lvgl",
        "third-party/esp-claw/components/lua_modules/lua_module_lvgl/src/lua_lvgl_font.c": "lua_module_lvgl",
        "components/loom_display/loom_display.c": "loom_display",
        "components/esp_lvgl_present/src/display/lvgl_present_display.c": "esp_lvgl_present",
        "vendor/loom_frozen_components/lvgl__lvgl/src/font/lv_font_montserrat_36.c": "lvgl__lvgl",
    }
    db = "build/compile_commands.json"
    entries = {row["file"]: row for row in json.loads(stock.pinned(BASE / db, stock.SOURCES[db]))}
    sections = run([NINJA, "-t", "commands", "-s", ELF], cwd=BUILD,
                   capture_output=True, text=True).stdout.strip().split(" && ", 2)
    if len(sections) != 3 or sections[0] != ":" or "check_ioctl_overlap.py" not in sections[2]:
        raise ValueError("unexpected S31 link command")
    argv = shlex.split(sections[1])
    compiler = Path(argv[0])
    if compiler.name != "riscv32-esp-elf-g++" or argv.count("-Wl,--wrap=esp_iris_platform_mark_healthy") != 1:
        raise ValueError("unexpected S31 toolchain or Iris confirmation seam")
    ota_entry = next(row for path, row in entries.items() if path.endswith("/app_update/esp_ota_ops.c"))
    ota_include = Path(ota_entry["file"]).parent / "include"
    if not (ota_include / "esp_ota_ops.h").is_file():
        raise ValueError("sealed IDF OTA header unavailable")

    def compile_one(name):
        original = BASE / name
        row = entries[str(original)]
        args = shlex.split(row["command"])
        if args[-4] != "-o" or args[-2:] != ["-c", str(original)] or Path(row["directory"]) != BUILD:
            raise ValueError(f"unexpected S31 compile entry: {name}")
        obj = s31 / Path(args[-3]).name
        font = name.endswith("/lv_font_montserrat_36.c")
        dirs = (s31 / "components/loom_display/include", s31 / "components/esp_lvgl_present/include",
                s31 / stock.LUA_MOD, original.parent, ota_include)
        flags = [flag for d in dirs for flag in ("-iquote", str(d))]
        if font:
            flags.append("-DLV_FONT_MONTSERRAT_36=1")
        run([*args[:-4], *flags, "-o", obj, "-c", original if font else s31 / name], cwd=BUILD)
        if obj.read_bytes()[18:20] != b"\xf3\x00":
            raise ValueError(f"not an S31 object: {name}")
        print(f"PASS S31 object {original.name}", flush=True)
        return obj

    with ThreadPoolExecutor(max_workers=3) as workers:
        objects = list(workers.map(compile_one, plan))
    ar = compiler.with_name("riscv32-esp-elf-ar")
    for library in dict.fromkeys(plan.values()):
        relative = f"esp-idf/{library}/lib{library}.a"
        copy = s31 / Path(relative).name
        shutil.copyfile(BUILD / relative, copy)
        members = run([ar, "t", copy], capture_output=True, text=True).stdout.splitlines()
        updates = [obj for obj, owner in zip(objects, plan.values()) if owner == library]
        # ESP-IDF repeats the component archives in its grouped link graph.
        # Replace every occurrence; leaving an original could mask the overlay.
        expected_references = 1 if library == "main" else 2
        if (any(members.count(obj.name) != 1 for obj in updates) or
                argv.count(relative) != expected_references):
            raise ValueError(f"archive identity mismatch: {library}")
        run([ar, "r", copy, *updates])
        argv = [str(copy) if arg == relative else arg for arg in argv]
    image = s31 / ELF
    argv[argv.index("-o") + 1] = str(image)
    maps = [i for i, item in enumerate(argv) if item.startswith("-Wl,--Map=")]
    if len(maps) != 1:
        raise ValueError("unexpected link map setting")
    argv[maps[0]] = f"-Wl,--Map={s31 / '504.map'}"
    argv.insert(1, WRAP)
    run(argv, cwd=BUILD)
    objdump = compiler.with_name("riscv32-esp-elf-objdump")

    def reaches(caller, callee):
        assembly = run([objdump, f"--disassemble={caller}", image],
                       capture_output=True, text=True).stdout
        return f"<{caller}>:" in assembly and re.search(r"<" + callee + r">", assembly)

    edges = {
        "app_main": "loom_platform_boot_launcher",
        "esp_iris_mark_healthy": "__wrap_esp_iris_platform_mark_healthy",
        "__wrap_esp_iris_platform_mark_healthy": "esp_iris_platform_mark_healthy",
        "esp_iris_platform_mark_healthy": "__wrap_esp_ota_mark_app_valid_cancel_rollback",
        "__wrap_esp_ota_mark_app_valid_cancel_rollback": "esp_ota_mark_app_valid_cancel_rollback",
        "loom_touch_irq": "display_service_touch_wake_from_isr",
    }
    for caller, callee in edges.items():
        if not reaches(caller, callee):
            raise ValueError(f"missing S31 call edge {caller} -> {callee}")
    elf = image.read_bytes()
    if elf[:6] != b"\x7fELF\x01\x01" or elf[16:20] != b"\x02\x00\xf3\x00":
        raise ValueError("not an S31 executable ELF")
    print("PASS S31 application link and native boot/Iris/OTA/touch call edges", flush=True)
    print(f"S31 ELF {len(elf)} bytes sha256={sha256(elf).hexdigest()} (temporary; no flash image)")


if __name__ == "__main__":
    stock, files = overlay.patches()
    with TemporaryDirectory(prefix="loom-autostart-504-") as directory:
        work = Path(directory)
        host(work)
        link(work, stock, files)
        if files != overlay.patches()[1]:
            raise ValueError("overlay changed during verification")
