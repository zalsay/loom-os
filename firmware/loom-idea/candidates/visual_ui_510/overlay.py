"""Render-only derivative of the sealed 509 IDEA application, not Vibe."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path

CAND = Path(__file__).resolve().parent
ROOT = CAND.parents[3]
PREV = CAND.with_name("runtime_clock_509")
RECEIPT = ROOT / ("copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/"
                  "执行记录/2026-12-11-ep04-idea-509-app-package/RESULT.json")
ENTRY = "main/loom_launcher_entry_499.inc"
FONT = "third-party/esp-claw/components/lua_modules/lua_module_lvgl/src/lua_lvgl_font.c"
FONT24 = "vendor/loom_frozen_components/lvgl__lvgl/src/font/lv_font_montserrat_24.c"


def digest(data):
    return sha256(data).hexdigest()


def baseline():
    raw = RECEIPT.read_bytes()
    if digest(raw) != "99b1494b1bb99c6dd2676d8c0f44feff93cbeec0dae2a566cc1c767740471cfc":
        raise ValueError("sealed 509 receipt changed")
    receipt = json.loads(raw)
    path = PREV / "overlay.py"
    if digest(path.read_bytes()) != receipt["source_sha256"][str(path.relative_to(ROOT))]:
        raise ValueError("sealed 509 generator changed")
    spec = importlib.util.spec_from_file_location("loom509_sealed", path)
    previous = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(previous)
    base, stock, files, entry, workload = previous.patches()
    if (receipt["passed"] is not True
            or {name: digest(data) for name, data in files.items()} != receipt["generated_sha256"]
            or digest(entry) != receipt["entry_sha256"]
            or digest(workload) != receipt["workload_sha256"]):
        raise ValueError("generated 509 sources differ from package")
    return base, stock, files, entry, workload, previous.load()


def entry_for(entry, replace):
    entry = replace(entry, b'local launcher = require("ui.launcher")\n',
                    (CAND / "visual.lua").read_bytes() + b"\n")
    entry = replace(entry, b"require_touch = true, expected_width = 480, expected_height = 480,",
                    b'''require_touch = true, expected_width = 480, expected_height = 480,
        status_height = 24, bg_color = "#000000", system_bar_color = "#000000",''')
    old_start = b"    local items = {\n"
    new_start = b"    assert(mounted.title:set_text(\"\"))\n    local function home()\n        visual.home(mounted, nav, DEMO, EXIT)\n"
    end = b"        control.publish(control.LAUNCHER)"
    remove = entry[entry.index(old_start):entry.index(end)]
    entry = replace(entry, remove, new_start)
    start = b"    local function local_view(title, view, passed)\n"
    end = b"            control.publish_demo(passed)"
    entry = replace(entry, entry[entry.index(start):entry.index(end)], b'''    local function local_view(view, passed)
        if view == control.DEMO then
            visual.demo(mounted, nav, passed)
''')
    entry = replace(entry, b"        else\n            control.publish(view)",
                    b"        else\n            visual.settings(mounted, nav)\n            control.publish(view)")
    entry = replace(entry, b'''            ui.clear_app_layer()
            ui.set_title("Local Demo")
            assert(mounted.lvgl.label(mounted.app_layer, {
                text = "Running timer test...", x = 20, y = 70,
            }))''', b"            visual.demo(mounted, nav, nil)")
    for state in (b"false", b"passed"):
        entry = replace(entry, b'local_view("Local Demo", control.DEMO, ' + state + b")",
                        b"local_view(control.DEMO, " + state + b")")
    return replace(entry, b'local_view("Settings (read only)", control.SETTINGS)',
                   b"local_view(control.SETTINGS)")


def patches():
    base, stock, previous, entry, workload, seed = baseline()
    stock.pinned(base / FONT24, "530fb723e9f225b8d203f359fdb70ec59ef2e1a043a6bc6ebaad0768050ec91e")
    entry = entry_for(entry, seed.replace)
    files = dict(previous)
    files[ENTRY] = seed.array("loom_launcher_entry_506", entry) + seed.array("loom_runtime_workload_508", workload)
    files[FONT] = seed.replace(files[FONT], b'''void lua_lvgl_apply_font_style_field(lua_State *L, int index, lv_obj_t *obj)
{
    (void)L;
    (void)index;
    (void)obj;
}''', b'''/* Two compiled Latin sizes: no filesystem or dynamic font dependency. */
#undef LV_FONT_MONTSERRAT_24
#define LV_FONT_MONTSERRAT_24 1
#include "src/font/lv_font_montserrat_24.c"
LV_FONT_DECLARE(lv_font_montserrat_36)

void lua_lvgl_apply_font_style_field(lua_State *L, int index, lv_obj_t *obj)
{
    lua_getfield(L, index, "loom_font_px");
    const lua_Integer px = lua_isinteger(L, -1) ? lua_tointeger(L, -1) : 0;
    lua_pop(L, 1);
    const lv_font_t *font = px == 24 ? &lv_font_montserrat_24 :
                            px == 36 ? &lv_font_montserrat_36 : NULL;
    if (font) {
        lv_obj_set_style_text_font(obj, font, 0);
        lv_obj_set_style_shadow_width(obj, 0, 0);
        if (lv_obj_has_class(obj, &lv_button_class))
            lv_obj_set_style_opa(obj, LV_OPA_80, LV_STATE_PRESSED);
    }
}''')
    return base, stock, files, entry, workload
