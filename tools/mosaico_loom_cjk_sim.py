#!/usr/bin/env python3
"""Use the existing official Fusion Pixel asset in guest memory, never host font files."""
import argparse
import hashlib
import json
from pathlib import Path
import mosaico_loom_ui_sim as base

FONT_SETUP = '''    assert(type(lv.font_load) == "function" and type(lv.set_default_font) == "function",
           "LOOM_UI_SIM font API unavailable")
    -- Both paths are inside the official WASM guest. No host files are mounted.
    -- Its font API only resolves SYSTEM/DATA roots, so copy the existing public
    -- preloaded font into this script's own transient DATA file, then unlink it.
    local source = assert(io.open("/fonts/fusion-pixel-12px.ttf", "rb"))
    local bytes = source:read(5159321)
    local eof = source:read(1)
    local closed = source:close()
    assert(closed and bytes and #bytes == 5159320 and eof == nil, "unexpected bundled font")
    local existing = io.open(sim_font_path, "rb")
    if existing then existing:close(); error("simulation font scratch already exists") end
    local target = assert(io.open(sim_font_path, "wb"))
    sim_font_owned = true
    local written = target:write(bytes)
    local target_closed = target:close()
    assert(written and target_closed, "simulation font copy failed")
    bytes = nil
    local font = assert(lv.font_load("loom-sim-fusion.ttf", { size = 24, cache_size = 96 }))
    assert(lv.set_default_font(font) == true, "LOOM_UI_SIM default font refused")
    print("LOOM_UI_SIM FONT FusionPixel size=24; guest-memory-only")
'''
FONT_CLEANUP = '''if sim_font_owned then
    assert(os.remove(sim_font_path), "simulation font scratch cleanup failed")
    print("LOOM_UI_SIM FONT_COPY_REMOVED; guest-memory-only")
end
'''


def build():
    data, manifest = base.build()
    opening = b"local ok, err = pcall(function()\n"
    closing = b'print("LOOM_UI_SIM CLEANUP initialized="'
    if data.count(opening) != 1 or data.count(closing) != 1:
        raise ValueError("frozen entry adaptation point changed")
    prefix = b'local sim_font_path = "/storage/loom-sim-fusion.ttf"\nlocal sim_font_owned = false\n'
    data = data.replace(opening, prefix + opening + FONT_SETUP.encode())
    data = data.replace(closing, FONT_CLEANUP.encode() + closing)
    manifest.update(kind="loom_minimal_ui_cjk_application_simulation",
                    source_modules_byte_unchanged=True, cleanup_policy_changed=False,
                    adaptation="bounded public font guest-memory copy and removal inside real lifecycle",
                    font_asset=dict(path="/fonts/fusion-pixel-12px.ttf", bytes=5159320,
                                    source="existing official DATA, no host font mount"),
                    guest_scratch="/storage/loom-sim-fusion.ttf", production_storage_access=False)
    manifest["bundle"]=dict(name="loom_cjk_sim.lua",bytes=len(data),sha256=hashlib.sha256(data).hexdigest())
    manifest["adapter"]=dict(path="tools/mosaico_loom_cjk_sim.py",
                            sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    return data, manifest


def prepare(directory):
    directory=Path(directory).absolute()
    if any(p.is_symlink() for p in (directory,*directory.parents)):
        raise ValueError("symlink destination rejected")
    data,manifest=build()
    directory.mkdir(parents=True,exist_ok=False)
    with (directory/manifest['bundle']['name']).open('xb') as stream: stream.write(data)
    with (directory/'manifest.json').open('x') as stream: json.dump(manifest,stream,ensure_ascii=False,indent=2)
    return manifest


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    print(json.dumps(prepare(parser.parse_args().directory),ensure_ascii=False,indent=2))
