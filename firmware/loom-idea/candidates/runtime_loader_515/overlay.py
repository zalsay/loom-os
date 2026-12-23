"""Generate the 515 searcher seam from the retained 499 Launcher owner."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path


CAND = Path(__file__).resolve().parent
SEED = CAND.with_name("launcher_runner_499") / "overlay.py"


def load_seed():
    spec = spec_from_file_location("loom_launcher_seed_499", SEED)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SEARCHER = r'''static int lua_launcher_system_search(lua_State *vm)
{
    size_t length = 0;
    const char *name = luaL_checklstring(vm, 1, &length);
    /* A module name is converted to one canonical /system path.  The
     * underlying asset reader still performs exact path and hash checks. */
    char path[192];
    static const char prefix[] = "/system/";
    const size_t prefix_length = sizeof(prefix) - 1;
    if (length == 0 || length > 180 || prefix_length + length + 4 >= sizeof(path) ||
        (length >= 4 && !memcmp(name + length - 4, ".lua", 4))) {
        lua_pushliteral(vm, "\n\tinvalid fixed SYSTEM module name");
        return 1;
    }
    memcpy(path, prefix, prefix_length);
    size_t out = prefix_length;
    for (size_t i = 0; i < length; ++i) {
        const unsigned char c = (unsigned char)name[i];
        if (c == '.') {
            if (!i || i + 1 == length || name[i - 1] == '.') {
                lua_pushliteral(vm, "\n\tinvalid fixed SYSTEM module name");
                return 1;
            }
            path[out++] = '/';
        } else if ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_') {
            path[out++] = (char)c;
        } else {
            lua_pushliteral(vm, "\n\tinvalid fixed SYSTEM module name");
            return 1;
        }
    }
    memcpy(path + out, ".lua", 5);
    out += 4;
    loom_system_view_t view;
    if (loom_system_read(path, out, &view) != LOOM_SYSTEM_OK) {
        lua_pushfstring(vm, "\n\tmodule not in fixed SYSTEM package: %s", path);
        return 1;
    }
    const unsigned char *text = view.data;
    size_t size = view.size;
    if (size >= 3 && text[0] == 0xef && text[1] == 0xbb && text[2] == 0xbf) {
        text += 3;
        size -= 3;
    }
    if (luaL_loadbufferx(vm, (const char *)text, size, path, "t") != LUA_OK)
        return lua_error(vm);
    return 1;
}
'''


def patches():
    seed = load_seed()
    files = seed.patches()
    name = "main/loom_launcher_runner.inc"
    source = files[name].decode()
    start = source.index("static int lua_launcher_system_search(lua_State *vm)")
    end = source.index("static void lua_launcher_base(lua_State *vm)", start)
    source = source[:start] + SEARCHER + "\n" + source[end:]
    source = source.replace('#include "loom_launcher_entry_499.inc"',
                            '#include "loom_launcher_entry_499.inc"\n#include "loom_system_assets.h"', 1)
    files[name] = source.encode()
    return files


if __name__ == "__main__":
    files = patches()
    body = files["main/loom_launcher_runner.inc"]
    assert b"module not in fixed SYSTEM package" in body
    print("PASS 515 searcher overlay", len(body), "bytes")
