"""Apply the retained Launcher runner to a fresh 496+498 source overlay."""
from hashlib import sha256
import importlib.util
from pathlib import Path

CAND = Path(__file__).resolve().parent
BASE = CAND.parents[1] / ".deps/display-build-496-stable-display"
LUA_MOD = "third-party/esp-claw/components/lua_modules/lua_module_lvgl/src/"
RUNTIME = LUA_MOD + "lua_lvgl_runtime.c"
PLATFORM = "main/loom_platform_display.c"
ASSETS = {
    "core/errors.lua", "core/navigation.lua", "core/ui_runtime.lua", "api/nav.lua", "ui/launcher.lua",
}
HANDOFF = {
    "overlay.py": "6f1fa555bf5b6f46e08d8f6e76f3b5fa0ca9c6ade2725bd68faad3a17eee9bea",
    "loom_launcher_handoff.inc": "a27dcab92820473f5fb4ff7caf2cca1f550cee9e0e0e2de1958b6ddb98bb1233",
    "loom_launcher_handoff.h": "2b148d8d4442db36ef957b59ee2ee0af64762943c49bccb8478bbbde8a39a012",
    "loom_home_lvgl.h": "5c150c78b2d7e72aea84de32042d1b2a4597dad2552bf157640baae885405b63",
}
SOURCES = {
    RUNTIME: "b53edb2c84d03de3eaaf7e36f3c142178e5fb397f46dcb04272ab556b3ff487a",
    PLATFORM: "c511d39b45ac53003ba177edcdcdc6228db94f5bc33d4765a3eb5ffe8ceb8bb4",
    "build/compile_commands.json": "dbf91fb3adeca2913950add4f6f5514c9a88fa42654b368733659f0fa04475a9",
    "runtime-assets/SYSTEM-ASSETS.json": "13aaeb26ac86073ecaefd770ba5e79f63408452bc7cf1bdeb9abdbee6858b7de",
}


def pinned(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"sealed input changed: {path}")
    return data


def patches(base=BASE):
    from json import loads
    handoff = CAND.with_name("launcher_handoff_498")
    for name, digest in HANDOFF.items():
        pinned(handoff / name, digest)
    spec = importlib.util.spec_from_file_location("real_handoff_498", handoff / "overlay.py")
    prior = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(prior)
    out = prior.patches(base)
    source = {name: pinned(base / name, sha) for name, sha in SOURCES.items()}
    manifest = loads(source["runtime-assets/SYSTEM-ASSETS.json"])["files"]
    for name in ASSETS:
        pinned(base / "runtime-assets" / name, manifest[name]["sha256"])
    entry = pinned(CAND.with_name("launcher_entry_497") / "entry.lua",
                   "2e3dd388756a8de280e4a5ba0625d6be5f2e13cb28e9ab72ccf9ccaf15acf4f9")
    anchor = b"    -- A Lua-level release is not VM-close permission or a panel receipt."
    if entry.count(anchor) != 1:
        raise ValueError("497 shutdown seam missing")
    entry = entry.replace(anchor,
        b'    if owner.native_cleanup == true then\n'
        b'        return report(ok and outcome or "failed", "native_cleanup_pending", not ok and outcome or nil)\n'
        b'    end\n' + anchor)
    lines = [", ".join(f"0x{b:02x}" for b in entry[i:i + 16]) for i in range(0, len(entry), 16)]
    out["main/loom_launcher_entry_499.inc"] = (
        "static const unsigned char loom_launcher_entry_499[] = {\n    " +
        ",\n    ".join(lines) + "\n};\n").encode()
    out[RUNTIME] = source[RUNTIME] + b'\n#include "loom_borrow_lvgl.inc"\n'
    out[PLATFORM] = source[PLATFORM] + b'\n#include "loom_launcher_runner.inc"\n'
    out["components/loom_display/include/loom_launcher_handoff.h"] = out.pop(
        "components/loom_display/loom_launcher_handoff.h")
    for name, folder in (
        ("loom_borrow_lvgl.h", LUA_MOD), ("loom_borrow_lvgl.inc", LUA_MOD),
        ("loom_launcher_runner.h", "main/"), ("loom_launcher_runner.inc", "main/"),
    ):
        out[folder + name] = (CAND / name).read_bytes()
    return out
