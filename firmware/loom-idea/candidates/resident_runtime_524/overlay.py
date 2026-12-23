"""524: add boot-local diagnostics to the exact 519 runner and USB service."""
from importlib.util import module_from_spec, spec_from_file_location
import json
import sys
from pathlib import Path

CAND = Path(__file__).resolve().parent
PARENT = CAND.with_name("resident_runtime_519")
spec = spec_from_file_location("resident_519", PARENT / "overlay.py")
parent = module_from_spec(spec)
spec.loader.exec_module(parent)
PROJECT, ROOT, load = parent.PROJECT, parent.ROOT, parent.load
MAIN = "main/main.c"
RUNNER = "main/loom_launcher_runner.inc"
PLATFORM = "main/loom_platform_display.c"


def modules():
    sys.path.insert(0, str(PROJECT / "tools"))
    try:
        import pack_runtime
        return sorted(pack_runtime.collect()["files"])
    finally:
        sys.path.pop(0)


def patches():
    base, stock, files = parent.patches()
    for name in ("loom_launcher_trace.h", "loom_launcher_trace.inc", "loom_trace_lua.inc"):
        files["main/" + name] = (CAND / name).read_bytes()
    files["main/loom_trace_modules.inc"] = "".join(
        json.dumps(f'[string "/system/{name}"]:') + ",\n" for name in modules()).encode()

    def insert(path, anchor, extra, *, before=False):
        src = files[path].decode()
        if src.count(anchor) != 1:
            raise ValueError(f"missing or ambiguous 519 marker in {path}: {anchor}")
        files[path] = src.replace(anchor, extra + anchor if before else anchor + extra).encode()

    insert(MAIN, "enum { LOOM_RPC_DIAGNOSTIC_STATUS = LOOM_RPC_RESULT + 1 };\n",
           '#include "loom_launcher_trace.inc"\n')
    insert(MAIN, "    if (xSemaphoreTake(lock, 0) != pdTRUE) return ESP_ERR_TIMEOUT;\n",
           "    if (loom_trace_query(r)) return loom_trace_rpc(r, out, capacity, size, ctx);\n",
           before=True)
    insert(PLATFORM, "    if (!loom_system_vfs_mounted() || s_launcher_job == UINT64_MAX) {\n",
           "        if (!s_launcher_job) LOOM_TRACE(1, TRACE_NO_SYSTEM, 0);\n")
    insert(RUNNER, '#include "loom_launcher_accept.h"\n', '#include "loom_trace_lua.inc"\n')
    insert(RUNNER, "    if (!vm) {\n", "        LOOM_TRACE(job, TRACE_NO_VM, 0);\n")
    for marker, code in (
        ("    lua_State *vm = loom_launcher_new_vm();", "LOOM_TRACE(job, TRACE_VM, 0);"),
        ("    int result = loom_display_launcher_begin(key, launcher_native_release, &s_resident_launcher,",
         "LOOM_TRACE(job, TRACE_DISPLAY, 0);"),
        ("        lua_close(vm); /* No display binding or Launcher bytecode was entered. */",
         "LOOM_TRACE(job, TRACE_DISPLAY_ERROR, result);"),
        ('    ESP_LOGI(TAG, "Launcher diagnostic stage=bind");', "LOOM_TRACE(job, TRACE_BIND, 0);"),
        ("    if (bind == ESP_OK) {", "if (bind != ESP_OK) LOOM_TRACE(job, TRACE_BIND_ERROR, bind);"),
        ("        lua_pushcfunction(vm, lua_launcher_execute);", "LOOM_TRACE(job, TRACE_SETUP, 0);"),
        ("            const int top = lua_gettop(vm);",
         "loom_trace_lua(vm, job, TRACE_SETUP_ERROR, out->lua_status);"),
        ("        if (out->lua_status == LUA_OK && !launcher_first_frame(vm, job == 1)) {",
         "if (out->lua_status == LUA_OK) LOOM_TRACE(job, TRACE_FRAME, 0);"),
        ('            ESP_LOGE(TAG, "Launcher diagnostic stage=first_frame result=not_admitted");',
         "LOOM_TRACE(job, TRACE_FRAME_REJECTED, 0);"),
        ("            s_resident_launcher.admitted = true;", "LOOM_TRACE(job, TRACE_ADMITTED, 0);"),
        ("            const char *reason = lua_type(vm, -1) == LUA_TSTRING ? lua_tostring(vm, -1) : NULL;",
         "if (out->lua_status != LUA_OK) loom_trace_lua(vm, job, TRACE_LOOP_ERROR, out->lua_status);"),
        ("    loom506_finish(clean);",
         "LOOM_TRACE(job, clean ? TRACE_EXITED : out->outcome != LOOM_LAUNCHER_USER_EXIT ?\n"
         "               TRACE_BAD_RETURN : TRACE_CLEANUP_ERROR, result);"),
    ):
        indent = marker[:len(marker) - len(marker.lstrip())]
        insert(RUNNER, marker + "\n", indent + code + "\n", before=True)
    return base, stock, files
