"""Retain 499 evidence; adapt fixed SYSTEM text to Lua's buffer loader."""
from hashlib import sha256
import importlib.util
from pathlib import Path

CAND = Path(__file__).resolve().parent
PRIOR = CAND.with_name("launcher_runner_499")
PINS = {
    "overlay.py": "f0682a727e767b1b02934cf3ca3a8b1ed61dd5d7214f77d3452e3c568836781b",
    "loom_launcher_runner.inc": "16ad56c5b197444a2c65ce69f1a555b4dfb3d271ff7b70a1f3868a8f29e6c297",
    "loom_launcher_runner.h": "7eba834a320582018e595a75861c8d7ffcfcb389bbe6c0d9981d5a8f0cb9e8c3",
    "loom_borrow_lvgl.inc": "6a1c6231e943fe765ab6df7e4dea2a78a3e5cdff5361a2c009ce4d718523a66a",
    "loom_borrow_lvgl.h": "f1f80889903f4ad7f303cdcbec0fad9f0b1fea1be2ff01739b640c3553114490",
    "fixture_widgets.lua": "8428e501e9113c3aab9cdcb48688795f84c8eb2dd60da48f3fb477b7a0d23467",
    "test_runner.c": "a28eafac5d671b53c24cbb949a8365aa143e95bb5df74ed031ae68bb126e8400",
}


def replace_one(data, before, after):
    if data.count(before) != 1:
        raise ValueError("expected exactly one 499 source seam")
    return data.replace(before, after, 1)


def inputs():
    sources = {name: (PRIOR / name).read_bytes() for name in PINS}
    for name, data in sources.items():
        if sha256(data).hexdigest() != PINS[name]:
            raise ValueError("499 source drift: " + name)
    spec = importlib.util.spec_from_file_location("launcher_runner_seed_500", PRIOR / "overlay.py")
    seed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(seed)
    changes = seed.patches()
    name = "main/loom_launcher_runner.inc"
    changes[name] = replace_one(changes[name],
        b'        if (luaL_loadbufferx(vm, (const char *)view.data, view.size, path, "t") != LUA_OK)',
        b'''        /* luaL_loadfilex skips one UTF-8 BOM; luaL_loadbufferx does not.
         * Keep the sealed asset and its digest unchanged. */
        const unsigned char *text = view.data;
        size_t size = view.size;
        if (size >= 3 && text[0] == 0xef && text[1] == 0xbb && text[2] == 0xbf) {
            text += 3;
            size -= 3;
        }
        if (luaL_loadbufferx(vm, (const char *)text, size, path, "t") != LUA_OK)''')
    host = replace_one(sources["test_runner.c"],
        b"    const bool kept = mutex_failure || rogue || no_home;",
        b'''    const int expected = scenario == OK ? LOOM_OK : expire ? LOOM_EXPIRED : LOOM_FAILED;
    if (ret != expected) {
        fprintf(stderr, "scenario=%d actual=%d expected=%d lua=%d outcome=%d cleanup=%d home=%d ticks=%u\\n",
                scenario, ret, expected, result.lua_status, result.outcome,
                result.handoff.cleanup_error, loom_diag_has_receipt(&result.handoff.home), ticks);
    }
    const bool kept = mutex_failure || rogue || no_home;''')
    host = replace_one(host, b"    panel.active = &boot;\n    default_display = &other;",
        b'''    fprintf(stderr, "Running Launcher scenario %d\\n", scenario);
    panel.active = &boot;
    default_display = &other;''')
    host = replace_one(host, b"    if (rogue) panel.active = &wrong;",
        b'''    if (!missing_asset && lua_gettop(key.vm) > 0 && lua_type(key.vm, -1) == LUA_TSTRING) {
        fprintf(stderr, "Launcher Lua error: %.240s\\n", lua_tostring(key.vm, -1));
    }
    if (rogue) panel.active = &wrong;''')
    return seed, changes, host, sources["fixture_widgets.lua"]
