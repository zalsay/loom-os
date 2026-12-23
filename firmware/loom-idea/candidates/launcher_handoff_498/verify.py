"""One host regression plus two isolated S31 object compiles; never links."""
from hashlib import sha256
import json
from pathlib import Path
import shlex
import subprocess
import tempfile

import overlay

DB = "build/compile_commands.json"
DB_SHA = "dbf91fb3adeca2913950add4f6f5514c9a88fa42654b368733659f0fa04475a9"
TARGETS = (overlay.OWNER_C, overlay.LVGL_C)
OWNER = overlay.OWNER.rstrip("/")
LVGL = overlay.LVGL.rstrip("/")
INCLUDE = overlay.ADAPTER + "include"
STUBS = {
    "esp_err.h": '#pragma once\ntypedef int esp_err_t;\nenum { ESP_OK, ESP_ERR_INVALID_ARG, '
                 'ESP_ERR_INVALID_STATE, ESP_ERR_NOT_SUPPORTED, ESP_ERR_TIMEOUT };\n',
    "lvgl.h": "#pragma once\ntypedef struct lv_display_t lv_display_t;\n"
              "typedef struct lv_obj_t lv_obj_t;\n",
    "display_service.h": '#pragma once\n#include "lvgl.h"\n#include "esp_err.h"\n'
                         'typedef void *display_service_session_handle_t;\n',
    "esp_lv_adapter.h": "",
    "loom_diag_present.h": "",
}


def check():
    overlay.sources()
    raw = (overlay.BASE / DB).read_bytes()
    if sha256(raw).hexdigest() != DB_SHA:
        raise ValueError("sealed compile database drift")
    return raw


def run(*, target_objects=True):
    raw = check()
    entries = json.loads(raw) if target_objects else ()
    with tempfile.TemporaryDirectory(prefix="loom-handoff-498-") as temp:
        work = Path(temp)
        changes = overlay.patches()
        for name, data in changes.items():
            path = work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        objects = {}
        for name in TARGETS if target_objects else ():
            src = overlay.BASE / name
            entry, = [entry for entry in entries if Path(entry["file"]) == src]
            argv = shlex.split(entry["command"])
            if argv[-4] != "-o" or argv[-2:] != ["-c", str(src)]:
                raise ValueError("unexpected 496 compile command")
            obj = work / (src.stem + ".o")
            decoded = [*argv[:-4], "-iquote", str(src.parent), "-I", str(work / INCLUDE),
                       "-o", str(obj), "-c", str(work / name)]
            subprocess.run(decoded, cwd=entry["directory"], check=True, timeout=18)
            data = obj.read_bytes()
            if data[:6] != b"\x7fELF\x01\x01" or data[18:20] != b"\xf3\0":
                raise ValueError("not an ELF32 little-endian RISC-V object")
            objects[name] = dict(bytes=len(data), sha256=sha256(data).hexdigest())
            print("PASS S31 object", name, flush=True)

        stubs = work / "stubs"
        stubs.mkdir()
        for name, data in STUBS.items():
            (stubs / name).write_text(data)
        binary = work / "host_handoff"
        subprocess.run(["/usr/bin/clang", "-std=c11", "-Wall", "-Wextra", "-Werror",
            "-fsanitize=address,undefined", "-I", str(stubs), "-I", str(work / INCLUDE),
            "-I", str(overlay.BASE / INCLUDE), "-I", str(work / OWNER), "-I", str(work / LVGL),
            str(overlay.CAND / "test_handoff.c"), "-o", str(binary)], check=True, timeout=14)
        cases = ("ok", "blocked", "wrong_screen", "stale", "partial", "late",
                 "wrong_generation", "busy_lock", "no_park", "late_cleanup")
        for case in cases:
            subprocess.run([str(binary), case], check=True, timeout=3)
    if check() != raw:
        raise ValueError("compile database drift after check")
    return dict(cases=cases, target_objects=objects, linked=False, device_requests=0)
