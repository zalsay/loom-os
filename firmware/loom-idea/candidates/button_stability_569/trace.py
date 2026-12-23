"""Trace the sealed IDEA app's native LVGL geometry at each click phase."""
import argparse
from importlib.util import module_from_spec, spec_from_file_location

import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

import stability_patch as change

CAND = Path(__file__).resolve().parent
PARENT = CAND.with_name("config_preview_568")
sys.path.insert(0, str(PARENT))
try:
    import build as sealed
finally:
    sys.path.remove(str(PARENT))

ARCH = sealed.ARCH.with_name("2026-12-18-ep04-idea-568-config-preview-corner-candidate")
PREP = sealed.ARCH.with_name("2026-12-18-ep04-idea-558-a5-prep")
BINARY = "loom-idea-568-main-app.bin"
IMAGE_PIN = "adb547a272b9b388cbd756d60f9baef83e61ee6dd02240dea4ac55b922ff035b"
RESULT_PIN = "49137baca89c1cdaa1ae4390c2b158e33468eb7dde103254d260ec4ed81d9c6e"
MANIFEST_PIN = "cd8b47be130aa53b7d034ba6bc2d1ac9cba961a0ad870d30d02c5a06ff1e8da2"
OLD_HOST = CAND.with_name("ui_kit_511") / "preview.c"
HOST_514 = CAND.with_name("app_lifecycle_514") / "preview.c"
need, pin = sealed.need, sealed.pin


def load(name, path):
    spec = spec_from_file_location(name, path)
    mod = module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def baseline_568(source):
    pin(PARENT / "build.py", "aadaa556934f585b14aa37912aa0c5fc7c9f0746748132bc97ea1f2cd5203dc9")
    old = json.loads(pin(ARCH / "RESULT.json", RESULT_PIN))
    raw = pin(ARCH / BINARY, IMAGE_PIN)
    manifest = json.loads(pin(ARCH / "SYSTEM-ASSETS.json", MANIFEST_PIN))["files"]
    _, prior_bin, _, prior_rows = sealed.baseline()
    _, _, runtime_source = sealed.b562.native_base()
    rows, assets = sealed.collect_system(source, runtime_source, prior_bin, prior_rows, shift=True)
    need(rows == manifest and all(val in raw and bytes.fromhex(rows[key]["sha256"]) in raw
                                  for key, val in assets.items()), "568 SYSTEM mismatch")
    return old, raw, rows, assets


def compile_host(work):
    load("pack_runtime", CAND.parents[1] / "tools/pack_runtime_candidate.py")
    sdk_overlay = sys.modules.pop("overlay", None)
    try:
        preview = load("pinned_lvgl_host_trace", CAND.with_name("app_lifecycle_514") / "preview.py")
    finally:
        if sdk_overlay is not None:
            sys.modules["overlay"] = sdk_overlay
    src = pin(OLD_HOST, "9268444e3aeaf01dcadecfc093904d3f491e4554f46b33a71c0ca63d2301e569")
    host = pin(HOST_514, "4eb4434758081b15e3045ab4ad86f0533c09779059a3a09ec7e08b405e01d862")
    def add(old, new):
        nonlocal src
        src = sealed.ui.replace(src, old, new)
    add("static void bounds(lv_obj_t *parent)", '#include "pointer_trace.inc"\n\nstatic void bounds(lv_obj_t *parent)')
    add("lv_tick_inc((uint32_t)luaL_checkinteger(L, 1)); return ok(L);",
        "lv_tick_inc((uint32_t)luaL_checkinteger(L, 1)); lv_anim_refr_now(); return ok(L);")
    add('    STYLE_INT(bg_opa);', '    STYLE_INT(bg_opa);\n    STYLE_INT(opa);')
    add('{"click", click}, {"capture", capture}, {NULL, NULL}};',
        '{"click", click}, {"capture", capture}, {"pointer", pointer_trace},\n'
        '        {"metrics", metrics}, {"scroll_fixture", scroll_fixture}, {NULL, NULL}};')
    add("static int create(lua_State *L)",
        '#include "loom_stationary_press_569.inc"\n\nstatic int create(lua_State *L)')
    add("    font_options(L, obj);\n    return wrap(L, obj);",
        "    font_options(L, obj);\n"
        "    if (type == 2) {\n"
        '        lua_getfield(L, 2, "loom_stationary_press");\n'
        "        if (lua_toboolean(L, -1)) loom_stationary_press_569(obj);\n"
        "        lua_pop(L, 1);\n"
        "    }\n"
        "    return wrap(L, obj);")
    shutil.copyfile(CAND / change.STABLE, work / change.STABLE)
    shim = work / "lvgl_trace.c"
    shim.write_bytes(src)
    shutil.copyfile(CAND / "pointer_trace.inc", work / "pointer_trace.inc")
    custom = work / "preview_trace.c"
    custom.write_bytes(sealed.ui.replace(host, '#include "../ui_kit_511/preview.c"', '#include "lvgl_trace.c"'))
    orig = preview.host.run

    def run(*args, **kwargs):
        if HOST_514 in args:
            args = tuple(custom if x == HOST_514 else x for x in args)
        if "-DLV_CONF_SKIP=1" in args:
            args += ("-DLV_USE_THEME_DEFAULT=1", "-DLV_THEME_DEFAULT_GROW=1",
                     "-DLV_THEME_DEFAULT_TRANSITION_TIME=80")
        return orig(*args, **kwargs)
    preview.host.run = run
    try:
        binary = preview.compile_host(work)
    finally:
        preview.host.run = orig
    return preview, binary


def exercise(preview, binary, source, out):
    out.mkdir(mode=0o700)
    data = out / "data"
    packages = data / "loom-os/packages"
    packages.mkdir(parents=True)
    for name in sorted((PREP / "待测包").glob("*.json")):
        shutil.copyfile(name, packages / name.name)
    preview.host.run(binary, CAND / "trace.lua", source, out, env={**os.environ, "LOOM_PREVIEW_DATA": str(data), "LOOM_TRACE_569": "1" if out.name == "569" else "0"})
    shutil.rmtree(data)


def small_summary(out):
    fields = ("depth","kind","x","y","right","bottom","transform_w","transform_h","scroll_y","pressed","focus",
              "recolor","opa","text")
    def table(name):
        return [dict(zip(fields, (int(value) if i not in (1, 13) else value for i, value in enumerate(line.split("\t")))))
                for line in (out / (name + ".tsv")).read_text().splitlines()]
    summary = {}
    for name in ("gear", "footer-install", "catalog-row", "catalog-cancel", "back-steady", "back-motion", "gear-motion"):
        before, held = table(name+"-before"), table(name+"-held")
        needle = [i for i, obj in enumerate(held) if obj["pressed"]]
        need(len(needle) == 1 and len(before) == len(held), "unexpected press state: " + name)
        idx = needle[0]
        down = table(name+"-down")
        up = table(name+"-up")
        timeline = [table(name+"-next-"+str(i)) for i in range(8)]
        want = [row["depth"] for row in timeline[-1] if row["kind"]=="label"]
        # Compare the Y of the second rendered text row (the first inside the content body).
        offsets = []
        final = [r for r in timeline[-1] if r["kind"]=="label" and r["depth"]==want[1]][0]["y"]
        for rows in timeline:
            row = next(r for r in rows if r["kind"]=="label" and r["depth"]==want[1])
            offsets.append(row["y"]-final)
        summary[name] = {
            "pressed_kind": held[idx]["kind"],
            "press_transform_y": [v[idx]["transform_h"] for v in (before, down, held, up)],
            "held_feedback": held[idx]["recolor"],
            "layout_deltas_held": [[a["x"]-b["x"],a["y"]-b["y"]] for a,b in zip(held,before)
                                   if (a["x"],a["y"]) != (b["x"],b["y"])],
            "ancestor_or_body_scroll": [sorted({row["scroll_y"] for row in rows}) for rows in (before, held, up)],
            "page_switch_body_y_offsets": offsets,
            "page_switch_min_opacity": [min(row["opa"] for row in step) for step in timeline],
        }
    header = b"P6\n480 480\n255\n"
    def ink_y(name, x, lo, hi):
        raw = (out / (name + ".ppm")).read_bytes()
        need(raw.startswith(header) and len(raw) == len(header) + 480 * 480 * 3, "invalid LVGL frame")
        data = raw[len(header):]
        ink = [y for y in range(lo, hi) if sum(data[3*(480*y+x):3*(480*y+x)+3]) > 15]
        return [min(ink), max(ink)]
    for name, x, lo, hi in (("gear", 421, 38, 105), ("footer-install", 365, 343, 434), ("back-steady", 215, 345, 433)):
        summary[name]["actual_raster_top_bottom"] = [
            ink_y(name + "-" + phase, x, lo, hi) for phase in ("before", "held", "up")]
    summary["scroll_fixture"] = {
        "before": max(r["scroll_y"] for r in table("scroll-before")),
        "after_drag": max(r["scroll_y"] for r in table("scroll-after")),
    }
    return summary


def run(out):
    out.mkdir(mode=0o700)
    with TemporaryDirectory(prefix="loom-569-click-trace-") as tmp:
        work = Path(tmp).resolve()
        source = work / "assets"
        baseline_568(source)
        preview, binary = compile_host(work)
        reports = {}
        for version in ("568", "569"):
            if version == "569":
                kit = source / "api/ui.lua"
                kit.write_bytes(change.ui_kit(kit.read_bytes()))
            target = out / version
            exercise(preview, binary, source, target)
            reports[version] = small_summary(target)
        for name in ("gear", "footer-install", "catalog-cancel", "back-steady", "back-motion", "gear-motion"):
            prior, fixed = reports["568"][name], reports["569"][name]
            need(prior["press_transform_y"] == [0, 0, 2, 2] and fixed["press_transform_y"] == [0, 0, 0, 0],
                 "unexpected button transforms for " + name)
            need(prior["held_feedback"] == fixed["held_feedback"] == 35 and
                 prior["layout_deltas_held"] == fixed["layout_deltas_held"] == [] and
                 prior["ancestor_or_body_scroll"] == fixed["ancestor_or_body_scroll"] == [[0], [0], [0]],
                 "feedback, fixed geometry or scroll regressed for " + name)
            need(fixed["page_switch_body_y_offsets"] == [0]*8, "569 page translated: " + name)
        for name in ("back-motion", "gear-motion"):
            need(reports["568"][name]["page_switch_body_y_offsets"] == [8, 6, 4, 2, 1, 0, 0, 0],
                 "baseline page drift not reproduced")
            need(reports["569"][name]["page_switch_min_opacity"] == [214, 221, 228, 235, 241, 248, 255, 255],
                 "new opacity feedback did not finish exactly")
        for name in ("gear", "footer-install", "back-steady"):
            old, new = (reports[ver][name]["actual_raster_top_bottom"] for ver in ("568", "569"))
            y1, y2 = old[0]
            need(old[1:] == [[y1-2,y2+2]]*2 and new == [[y1,y2]]*3, "rendered border moved: " + name)
        need(reports["568"]["catalog-row"] == reports["569"]["catalog-row"], "row handling changed")
        for ver, report in reports.items():
            need(report["scroll_fixture"]["before"] == 0 and report["scroll_fixture"]["after_drag"] > 55,
                 "manual scroll stopped in " + ver)
        for ver in ("568", "569"):
            for name in ("gear-before", "gear-held", "back-motion-next-0", "back-motion-next-7"):
                frame = (out / ver / (name+".ppm")).read_bytes()
                offset = len(b"P6\n480 480\n255\n")
                rows = [frame[i:i+1440] for i in range(offset, len(frame), 1440)]
                preview.host.png(out / (ver+"-"+name+".png"), rows)
        (out / "TRACE.json").write_text(json.dumps(reports, indent=2) + "\n")
        print("PASS six real button paths; from 2px grow to 0; retained press recolor; optional 8px page travel replaced by fade; focus and scrolling retained.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("new_output", type=Path)
    a = p.parse_args()
    run(a.new_output.absolute())
