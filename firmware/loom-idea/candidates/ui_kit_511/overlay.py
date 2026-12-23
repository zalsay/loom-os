"""Embed the shared Lua UI Kit and page declarations in the sealed 510 owner."""
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path

CAND = Path(__file__).resolve().parent
ROOT = CAND.parents[3]
PREV = CAND.with_name("visual_ui_510")
KIT = ROOT / "api/ui.lua"
RECEIPT = ROOT / ("copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/"
                  "执行记录/2026-12-12-ep04-idea-510-app-package/RESULT.json")
ENTRY = "main/loom_launcher_entry_499.inc"
FONT = "third-party/esp-claw/components/lua_modules/lua_module_lvgl/src/lua_lvgl_font.c"


def load(name, path):
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def digest(data):
    return sha256(data).hexdigest()


def patches():
    raw = RECEIPT.read_bytes()
    if digest(raw) != "b8ca219aee3dbb325599168e7a573eb63ce6d90b0c9dc92586e49a4aafe055db":
        raise ValueError("510 package receipt changed")
    receipt = json.loads(raw)
    for path in (PREV / "overlay.py", PREV / "visual.lua"):
        if digest(path.read_bytes()) != receipt["source_sha256"][str(path.relative_to(ROOT))]:
            raise ValueError(f"510 source changed: {path.name}")
    previous = load("sealed_510", PREV / "overlay.py")
    base, stock, files, entry, workload = previous.patches()
    if (not receipt["passed"] or digest(entry) != receipt["entry_sha256"]
            or digest(workload) != receipt["workload_sha256"]
            or {k: digest(v) for k, v in files.items()} != receipt["generated_sha256"]):
        raise ValueError("510 generated baseline changed")

    seed = load("loom_array_tools", CAND.with_name("runtime_workload_508") / "overlay.py")
    # The fixed IDEA owner does not load a writable module search path.
    source = (b"local kit = (function()\n" + KIT.read_bytes() + b"\nend)()\n"
              + (CAND / "pages.lua").read_bytes() + b"\n")
    entry = seed.replace(entry, (PREV / "visual.lua").read_bytes(), source)
    entry = seed.replace(entry, b'    assert(mounted.title:set_text(""))', b'''    assert(mounted.title:set_text(""))
    local view = kit.new_kit(mounted.lvgl, mounted.app_layer, mounted.app_width, mounted.app_height)
    local visual = pages(view, nav, DEMO, EXIT, mounted.width .. " x " .. mounted.height)
    local function pump(ms)
        local processed = ui.process_events(ms)
        if processed ~= false then view.step(ms) end
        return processed
    end''')
    for before, after in (
        (b"visual.home(mounted, nav, DEMO, EXIT)", b"visual.home()"),
        (b"visual.settings(mounted, nav)", b"visual.settings()"),
        (b"visual.demo(mounted, nav, nil)", b"visual.demo(nil)"),
        (b"visual.demo(mounted, nav, passed)", b"visual.demo(passed)"),
        (b"pcall(ui.process_events, 20)", b"pcall(pump, 20)"),
        (b"assert(ui.process_events(20)", b"assert(pump(20)"),
    ):
        entry = seed.replace(entry, before, after)
    files[ENTRY] = seed.array("loom_launcher_entry_506", entry) + seed.array("loom_runtime_workload_508", workload)
    return base, stock, files, entry, workload
