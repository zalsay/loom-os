"""505: initialize the standalone Launcher VM before it can borrow LVGL."""
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

CAND = Path(__file__).resolve().parent
PREVIOUS = CAND.with_name("launcher_autostart_504")
RUNNER = "main/loom_launcher_runner.inc"
OLD_RUNNER_SHA = "aa0acbf0db3ed99356fa4488e9cfb1e5ed36f4c8e8ea65e25e8b8aec718209bd"
RUN_DECL = b"int loom_launcher_run_once(uint64_t job, uint32_t home_ms,"
CREATE = b"    lua_State *vm = luaL_newstate();\n"
FACTORY = b"""static lua_State *loom_launcher_new_vm(void)
{
    lua_State *vm = luaL_newstate();
    if (vm) {
        /* No cap_lua job owns this VM. The borrowed LVGL event pump still
         * consults its job context. On S31 a zeroed slot is a null pointer;
         * Lua also inherits this slot when it creates a coroutine. */
        memset(lua_getextraspace(vm), 0, LUA_EXTRASPACE);
    }
    return vm;
}

"""


def checked(path, expected):
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"sealed input changed: {path}")
    return data


def sealed_504():
    path = PREVIOUS / "overlay.py"
    checked(path, "49b64b17807e44233963c8755789e0a072d205c93173862f22e7436b1dd8c293")
    spec = spec_from_file_location("loom_sealed_504", path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    stock, changes = module.patches()
    if sha256(changes[RUNNER]).hexdigest() != OLD_RUNNER_SHA:
        raise ValueError("sealed 504 Launcher runner changed")
    return module.BASE, stock, changes


def patches():
    _, stock, changes = sealed_504()
    old = changes[RUNNER]
    if old.count(RUN_DECL) != 1 or old.count(CREATE) != 1:
        raise ValueError("missing or ambiguous standalone VM constructor")
    changes[RUNNER] = old.replace(CREATE, b"    lua_State *vm = loom_launcher_new_vm();\n", 1).replace(
        RUN_DECL, FACTORY + RUN_DECL, 1)
    return stock, changes
