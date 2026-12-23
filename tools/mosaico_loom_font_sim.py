#!/usr/bin/env python3
"""Font-enabled application-only bundle; preserve the frozen v1 and production sources."""
import argparse
import hashlib
import json
from pathlib import Path

import mosaico_loom_ui_sim as base

FONT_SETUP = '''    -- Official simulator DATA font; never a host/production file mount.
    assert(type(lv.font_load) == "function" and type(lv.set_default_font) == "function",
           "LOOM_UI_SIM font API unavailable")
    local font = assert(lv.font_load({ size = 20, cache_size = 96 }))
    assert(lv.set_default_font(font) == true, "LOOM_UI_SIM default font refused")
    print("LOOM_UI_SIM FONT NotoSansSC size=20; application-only")
'''


def build():
    data, manifest = base.build()
    marker = b"local ok, err = pcall(function()\n"
    if data.count(marker) != 1:
        raise ValueError("frozen entry font insertion point changed")
    data = data.replace(marker, marker + FONT_SETUP.encode("utf-8"))
    manifest.update(kind="loom_minimal_ui_font_application_simulation",
                    adaptation="font setup inside existing protected cleanup scope only",
                    font_path="official default fonts/NotoSansSC-Regular-sub.ttf (simulator alias)",
                    source_modules_byte_unchanged=True, cleanup_policy_changed=False)
    manifest["bundle"] = dict(name="loom_font_sim.lua", bytes=len(data),
                              sha256=hashlib.sha256(data).hexdigest())
    manifest["adapter"] = dict(path="tools/mosaico_loom_font_sim.py",
                              sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    return data, manifest


def prepare(directory):
    directory = Path(directory).absolute()
    if any(p.is_symlink() for p in (directory, *directory.parents)):
        raise ValueError("symlink destination rejected")
    data, manifest = build()
    directory.mkdir(parents=True, exist_ok=False)
    with (directory / manifest["bundle"]["name"]).open("xb") as stream:
        stream.write(data)
    with (directory / "manifest.json").open("x") as stream:
        json.dump(manifest, stream, ensure_ascii=False, indent=2)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(json.dumps(prepare(parser.parse_args().directory), ensure_ascii=False, indent=2))
