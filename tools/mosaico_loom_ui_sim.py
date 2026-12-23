#!/usr/bin/env python3
"""Bundle only Loom's public UI modules for application-level simulation.

Preparation never runs Lua, opens a browser, starts a server or touches a board.
The separate entry is not main.lua, a deployable Runtime, or a touch substitute.
"""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODULES = {
    "core.errors": "core/errors.lua",
    "core.ui_runtime": "core/ui_runtime.lua",
    "core.navigation": "core/navigation.lua",
    "api.nav": "api/nav.lua",
    "ui.launcher": "ui/launcher.lua",
}
ENTRY = "tools/mosaico_loom_ui_sim.lua"
LIMIT = 256 * 1024


def source(root, relative):
    path = Path(root).absolute() / relative
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError("symlink input rejected: " + relative)
    if not path.is_file() or not 0 < path.stat().st_size <= LIMIT:
        raise ValueError("missing, empty or oversized input: " + relative)
    data = path.read_bytes()
    # Lua source embedded inside a function cannot carry a leading UTF-8 BOM.
    text = data.decode("utf-8-sig")
    if "\0" in text:
        raise ValueError("NUL in Lua input: " + relative)
    return text, dict(bytes=len(data), sha256=hashlib.sha256(data).hexdigest(),
                      leading_utf8_bom_removed=data.startswith(b"\xef\xbb\xbf"))


def build(root=ROOT):
    parts = ["-- LOOM APPLICATION-ONLY SIMULATION. DO NOT DEPLOY TO A DEVICE.\n"]
    inputs = {}
    for module, relative in MODULES.items():
        text, inputs[relative] = source(root, relative)
        parts.append("assert(package.loaded[%s] == nil and package.preload[%s] == nil, "
                     "'fresh Lua state required')\n" % (json.dumps(module), json.dumps(module)))
        parts.append("package.preload[%s] = function(...)\n%s\nend\n" %
                     (json.dumps(module), text))
    entry, inputs[ENTRY] = source(root, ENTRY)
    parts.append(entry)
    data = "".join(parts).encode("utf-8")
    manifest = dict(schema=1, kind="loom_minimal_ui_application_simulation",
                    inputs=inputs, modules=MODULES, entry=ENTRY,
                    bundle=dict(name="loom_ui_sim.lua", bytes=len(data),
                                sha256=hashlib.sha256(data).hexdigest()),
                    production_entry_included=False, production_touch_policy_changed=False,
                    hardware_touch_emulated=False, runtime_executed=False,
                    excluded=["main.lua", "bootstrap.lua", "storage", "http_control",
                              "autostart", "board", "app data", "credentials"])
    return data, manifest


def prepare(directory):
    directory = Path(directory).absolute()
    if any(p.is_symlink() for p in (directory, *directory.parents)):
        raise ValueError("symlink destination rejected")
    data, manifest = build()
    directory.mkdir(parents=True, exist_ok=False)
    with (directory / "loom_ui_sim.lua").open("xb") as stream:
        stream.write(data)
    with (directory / "manifest.json").open("x") as stream:
        json.dump(manifest, stream, ensure_ascii=False, indent=2)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(prepare(args.directory), ensure_ascii=False, indent=2))
