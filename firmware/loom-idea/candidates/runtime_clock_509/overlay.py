"""Minimal clock/owner-loop derivative of the sealed 508 main_app."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path

CAND = Path(__file__).resolve().parent
PREV = CAND.with_name("runtime_workload_508")
RECEIPT = CAND.parents[3] / (
    "copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/"
    "执行记录/2026-12-09-ep04-idea-508-app-package/RESULT.json")
RECEIPT_SHA = "6aab1431bf72251dc71b282a8f826ec39ead09918fdd375306ef425ef61d05ca"


def load():
    spec = importlib.util.spec_from_file_location("loom508_overlay", PREV / "overlay.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def digest(data):
    return sha256(data).hexdigest()


def entry_for(old, replace):
    def edit(before, after):
        nonlocal old
        old = replace(old, before.encode(), after.encode())

    edit("    local exit = false", "    local exit, workload = false, nil")
    edit('text = passed and "Runtime PASS\\nTimer fired; service stopped"',
         'text = passed and "Runtime PASS\\nMonotonic timer; service stopped"')
    edit('''            local ok, passed = pcall(function() return require("loom_runtime_workload").run() end)
            return local_view("Local Demo", control.DEMO, ok and passed == true)''',
         '''            ui.clear_app_layer()
            ui.set_title("Local Demo")
            assert(mounted.lvgl.label(mounted.app_layer, {
                text = "Running timer test...", x = 20, y = 70,
            }))
            local ok, task = pcall(function()
                return require("loom_runtime_workload").begin(control.monotonic_ms)
            end)
            if not ok or not task then return local_view("Local Demo", control.DEMO, false) end
            workload = task
            return true''')
    edit('''            assert(ui.process_events(20) ~= false, "LVGL event processing failed")
            if not navigation.has_pending() then''',
         '''            local was_running = workload ~= nil
            if was_running then
                local ok, processed = pcall(ui.process_events, 20)
                if not ok or processed == false then
                    workload.cancel()
                    error("LVGL event processing failed")
                end
                local passed = workload.step()
                if passed ~= nil then
                    workload = nil
                    assert(local_view("Local Demo", control.DEMO, passed))
                end
            else
                assert(ui.process_events(20) ~= false, "LVGL event processing failed")
            end
            if not was_running and not navigation.has_pending() then''')
    edit("            if navigation.has_pending() then",
         "            if not was_running and navigation.has_pending() then")
    return old


def patches():
    prev = load()
    base, stock, old = prev.patches()
    receipt = RECEIPT.read_bytes()
    if digest(receipt) != RECEIPT_SHA or json.loads(receipt)["generated_sha256"] != {
            name: digest(blob) for name, blob in old.items()}:
        raise ValueError("508 package inputs changed")

    # Recover the generated 508 entry, and verify its two arrays before editing.
    first = old[prev.ENTRY].split(b"static const unsigned char loom_runtime_workload_508", 1)[0]
    body = first.split(b"{", 1)[1]
    previous_entry = bytes(int(token, 16) for token in body.split(b"}", 1)[0]
                           .replace(b",", b" ").split())
    if (first != prev.array("loom_launcher_entry_506", previous_entry)
            or old[prev.ENTRY] != first + prev.array("loom_runtime_workload_508",
                                                    (PREV / "workload.lua").read_bytes())):
        raise ValueError("unexpected 508 embedded entry or workload")
    entry = entry_for(previous_entry, prev.replace)
    workload = (CAND / "workload.lua").read_bytes()
    files = dict(old)
    files[prev.ENTRY] = prev.array("loom_launcher_entry_506", entry) + prev.array(
        "loom_runtime_workload_508", workload)
    files[prev.LUA_CONTROL] = prev.replace(old[prev.LUA_CONTROL],
        b"static int loom506_lua_open(lua_State *vm)\n", b"""static int loom509_lua_monotonic_ms(lua_State *vm)
{
    if (!loom506_lua_owner(vm) || !s_resident_launcher.admitted)
        return luaL_error(vm, "Launcher not admitted");
    const int64_t us = esp_timer_get_time();
    if (us < 0) return luaL_error(vm, "invalid monotonic clock");
    lua_pushinteger(vm, us / 1000);
    return 1;
}

static int loom506_lua_open(lua_State *vm)
""")
    files[prev.LUA_CONTROL] = prev.replace(files[prev.LUA_CONTROL],
        b'{"publish_demo", loom508_lua_publish_demo}, {NULL, NULL}',
        b'{"publish_demo", loom508_lua_publish_demo},\n'
        b'        {"monotonic_ms", loom509_lua_monotonic_ms}, {NULL, NULL}')
    if {name for name in files if files[name] != old[name]} != {prev.ENTRY, prev.LUA_CONTROL}:
        raise ValueError("unexpected 509 overlay scope")
    return base, stock, files, entry, workload
