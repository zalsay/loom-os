"""Derivative of the sealed 507 main_app; fixed Runtime workload only."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path

CAND = Path(__file__).resolve().parent
PREV = CAND.with_name("launcher_reopen_507")
ROOT = CAND.parents[3]
RECEIPT = ROOT / ("copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/"
                  "执行记录/2026-12-09-ep04-idea-507-app-package/RESULT.json")
RUNNER = "main/loom_launcher_runner.inc"
ENTRY = "main/loom_launcher_entry_499.inc"
CONTROL = "main/loom_launcher_control.inc"
HEADER = "main/loom_launcher_control.h"
LUA_CONTROL = "main/loom_launcher_control_lua.inc"
MODULES = ("core.resources", "core.service_runner", "core.timers", "api.timer")
CHANGED = {RUNNER, ENTRY, CONTROL, HEADER, LUA_CONTROL}


def digest(data):
    return sha256(data).hexdigest()


def replace(src, before, after):
    if src.count(before) != 1:
        raise ValueError(f"507 seam missing or ambiguous: {before!r}")
    return src.replace(before, after, 1)


def array(symbol, data):
    rows = [", ".join(f"0x{b:02x}" for b in data[i:i + 16]) for i in range(0, len(data), 16)]
    return (f"static const unsigned char {symbol}[] = {{\n    " + ",\n    ".join(rows) + "\n};\n").encode()


def baseline():
    spec = importlib.util.spec_from_file_location("sealed_507_overlay", PREV / "overlay.py")
    previous = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(previous)
    base, stock, files = previous.patches()
    receipt = json.loads(RECEIPT.read_bytes())
    if (receipt["passed"] is not True or receipt["source_vector_sha256"] !=
            "cab4b6865995eba2762c177ddbc68fb385cfd6439c4e0d0a23791f7e8d1f7b8a" or
            {name: digest(data) for name, data in files.items()} != receipt["generated_sha256"] or
            digest(json.dumps(receipt["generated_sha256"], sort_keys=True, separators=(",", ":")).encode()) !=
            receipt["source_vector_sha256"]):
        raise ValueError("507 sources differ from the packaged reference")
    return base, stock, files


def patches():
    base, stock, old = baseline()
    files = dict(old)
    manifest = json.loads(stock.pinned(base / "runtime-assets/SYSTEM-ASSETS.json",
                                       stock.SOURCES["runtime-assets/SYSTEM-ASSETS.json"]))["files"]
    entries = []
    for module in MODULES:
        name = module.replace(".", "/") + ".lua"
        stock.pinned(base / "runtime-assets" / name, manifest[name]["sha256"])
        entries.append(f'        {{"{module}", "/system/{name}"}},\n'.encode())

    entry = (CAND.with_name("launcher_control_506") / "entry.lua").read_bytes()
    if array("loom_launcher_entry_506", entry) != old[ENTRY]:
        raise ValueError("507 Launcher entry mismatch")
    entry = replace(entry, b'    local function local_view(title, view)',
                    b'    local function local_view(title, view, passed)')
    entry = replace(entry, b'        control.publish(view)', b'''        if view == control.DEMO then
            assert(mounted.lvgl.label(mounted.app_layer, {
                text = passed and "Runtime PASS\\nTimer fired; service stopped"
                    or "Runtime FAIL\\nSelf-test did not complete",
                x = 20, y = 155, text_color = passed and "#8de6ad" or "#ff9a9a",
            }))
            control.publish_demo(passed)
        else
            control.publish(view)
        end''')
    entry = replace(entry, b'            return local_view("Local Demo", control.DEMO)', b'''            local ok, passed = pcall(function() return require("loom_runtime_workload").run() end)
            return local_view("Local Demo", control.DEMO, ok and passed == true)''')
    files[ENTRY] = array("loom_launcher_entry_506", entry) + array(
        "loom_runtime_workload_508", (CAND / "workload.lua").read_bytes())

    files[RUNNER] = replace(old[RUNNER], b'        {"ui.launcher", "/system/ui/launcher.lua"},\n',
                            b'        {"ui.launcher", "/system/ui/launcher.lua"},\n' + b"".join(entries))
    files[RUNNER] = replace(files[RUNNER], b"    const char *name = luaL_checklstring(vm, 1, &length);\n",
                            b'''    const char *name = luaL_checklstring(vm, 1, &length);
    if (length == sizeof("loom_runtime_workload") - 1 &&
        !memcmp(name, "loom_runtime_workload", length)) {
        if (luaL_loadbufferx(vm, (const char *)loom_runtime_workload_508,
                sizeof(loom_runtime_workload_508), "@loom_idea/runtime_workload.lua", "t") != LUA_OK)
            return lua_error(vm);
        return 1;
    }
''')
    files[RUNNER] = replace(files[RUNNER], b"    luaL_requiref(vm, LUA_TABLIBNAME, luaopen_table, 1);",
                            b"    luaL_requiref(vm, LUA_MATHLIBNAME, luaopen_math, 1);\n"
                            b"    lua_pop(vm, 1);\n"
                            b"    luaL_requiref(vm, LUA_TABLIBNAME, luaopen_table, 1);")

    files[CONTROL] = replace(old[CONTROL], b"void loom506_publish(enum loom506_view view)\n", b"""static void loom508_publish_view(enum loom506_view view, bool passed)
""")
    files[CONTROL] = replace(files[CONTROL], b"        if (view != loom506_target(loom506.action))",
                             b"        if (!passed || view != loom506_target(loom506.action))")
    files[CONTROL] = replace(files[CONTROL], b"void loom506_finish(bool home_presented)\n", b"""void loom506_publish(enum loom506_view view)
{
    loom508_publish_view(view, view != LOOM506_DEMO);
}

void loom508_publish_demo(bool passed)
{
    loom508_publish_view(LOOM506_DEMO, passed);
}

void loom506_finish(bool home_presented)
""")
    files[HEADER] += b"\nvoid loom508_publish_demo(bool passed);\n"
    files[LUA_CONTROL] = replace(old[LUA_CONTROL], b"static int loom506_lua_open(lua_State *vm)\n", b"""static int loom508_lua_publish_demo(lua_State *vm)
{
    luaL_checktype(vm, 1, LUA_TBOOLEAN);
    if (!loom506_lua_owner(vm) || !s_resident_launcher.admitted)
        return luaL_error(vm, "Launcher not admitted");
    loom508_publish_demo(lua_toboolean(vm, 1));
    return 0;
}

static int loom506_lua_open(lua_State *vm)
""")
    files[LUA_CONTROL] = replace(files[LUA_CONTROL], b'{"publish", loom506_lua_publish}, {NULL, NULL}',
                                  b'{"publish", loom506_lua_publish},\n'
                                  b'        {"publish_demo", loom508_lua_publish_demo}, {NULL, NULL}')
    if old.keys() != files.keys() or {name for name in files if files[name] != old[name]} != CHANGED:
        raise ValueError("unexpected Runtime workload overlay scope")
    return base, stock, files
