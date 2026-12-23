"""Fix the missing tiny-TTF-disabled symbol in the sealed 501 candidate."""
import importlib.util
from pathlib import Path

CAND = Path(__file__).resolve().parent
BASE = CAND.parents[1] / ".deps/display-build-496-stable-display"
PREVIOUS = CAND.with_name("launcher_manual_501")
FONT = "vendor/loom_frozen_components/lvgl__lvgl/src/font/lv_font_montserrat_36.c"
LUA_FONT = "third-party/esp-claw/components/lua_modules/lua_module_lvgl/src/lua_lvgl_font.c"


def patches():
    spec = importlib.util.spec_from_file_location("launcher_seed_502", PREVIOUS / "overlay.py")
    seed = importlib.util.module_from_spec(spec)
    from hashlib import sha256
    if sha256((PREVIOUS / "overlay.py").read_bytes()).hexdigest() != "79a9da59874e75d1b953d9233f85b09339a17a895ee391b2568b8f53513e262a":
        raise ValueError("501 overlay changed")
    spec.loader.exec_module(seed)
    for name, digest in (
        ("loom_manual_screen.inc", "751f61b62fb95a827be6d0381bf3e4ff8da44e7189e9d55baf4255f759e347df"),
        ("loom_manual_gate.h", "14b78024062718657c1da801b928d05e58c31be60106772fb6c0d1a4b34c00eb"),
        ("test_manual.c", "5009268f9c1f33268145e7a51a00a4da71d1db7190bc635456f2b76c3bf1f032"),
    ):
        seed.pin(PREVIOUS / name, digest)
    stock, changes = seed.patches()
    source = seed.pin(BASE / LUA_FONT, "0fa67b3c98f7e4f100f1f136f46047599d53809efa19ae45af4931bd90a68db3")
    anchor = b"static int lua_lvgl_font_load_disabled(lua_State *L)"
    if source.count(anchor) != 1:
        raise ValueError("tiny-TTF-disabled branch drift")
    changes[LUA_FONT] = source.replace(anchor, b"""/* No dynamic font can be selected in this build. Leave LVGL's built-in
 * or explicitly styled font alone, as in the enabled branch with no font. */
void lua_lvgl_apply_default_font_locked(lv_obj_t *obj)
{
    (void)obj;
}

""" + anchor, 1)
    return stock, changes
