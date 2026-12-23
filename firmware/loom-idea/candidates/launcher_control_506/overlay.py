"""506 changes only the generated IDEA Launcher and application wiring."""
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

CAND = Path(__file__).resolve().parent
PREVIOUS = CAND.with_name("launcher_autostart_505")
MAIN = "main/main.c"
RUNNER = "main/loom_launcher_runner.inc"
ENTRY = "main/loom_launcher_entry_499.inc"
EXTRA = ("loom_launcher_control.h", "loom_launcher_control.inc", "loom_launcher_control_lua.inc")
PINS = {
    MAIN: "6454d55e9294b8ffbef1da3783070e9eee1c38c62a06a384639e0d5a623ee64f",
    RUNNER: "de11bcecf642bef7ea4496725018a84ce214772f3c281f138644a49b6b3481c1",
    ENTRY: "9353fac4371d62879a5c43fb702318d8fd8c15cf28ebfd5aaab9f92df5065033",
}


def replace(data, old, new):
    if data.count(old) != 1:
        raise ValueError(f"missing or ambiguous 505 seam: {old!r}")
    return data.replace(old, new, 1)


def baseline():
    source = PREVIOUS / "overlay.py"
    if sha256(source.read_bytes()).hexdigest() != "be2a9a006fe2ffd2cae3af615d40307bd58d213c040919a0a76b4a089e16af88":
        raise ValueError("sealed 505 overlay changed")
    spec = spec_from_file_location("sealed_505_for_506", source)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    base, _, _ = module.sealed_504()
    stock, old = module.patches()
    if any(sha256(old[name]).hexdigest() != digest for name, digest in PINS.items()):
        raise ValueError("sealed generated 505 sources changed")
    return base, stock, old


def patches():
    base, stock, old = baseline()
    files = dict(old)
    for name in EXTRA:
        files["main/" + name] = (CAND / name).read_bytes()

    files[MAIN] = replace(old[MAIN], b'#include "sdkconfig.h"\n',
        b'''#include "sdkconfig.h"
#if !CONFIG_ESP_IRIS_TRANSPORT_USB || defined(CONFIG_ESP_IRIS_TRANSPORT_TCP) || \\
    defined(CONFIG_ESP_IRIS_TRANSPORT_UART) || defined(CONFIG_ESP_IRIS_TRANSPORT_USB_SERIAL_JTAG)
#error "506 Launcher control requires USB-only Iris"
#endif
#include "loom_launcher_control.inc"
''')
    # The retained Iris table has eight entries: five Loom + three recovery.
    # Route only previously unsupported nonempty STATUS requests; no new slot.
    files[MAIN] = replace(files[MAIN], b"    *size = 0;\n    if (xSemaphoreTake",
        b"""    *size = 0;
    if (r->service_id == LOOM_IRIS_SERVICE && r->method_id == LOOM_RPC_STATUS && r->payload_size)
        return loom506_rpc(r, out, capacity, size);
    if (xSemaphoreTake""")

    entry = (CAND / "entry.lua").read_bytes()
    lines = [", ".join(f"0x{b:02x}" for b in entry[i:i+16]) for i in range(0, len(entry), 16)]
    files[ENTRY] = ("static const unsigned char loom_launcher_entry_506[] = {\n    " +
                    ",\n    ".join(lines) + "\n};\n").encode()
    runner = replace(old[RUNNER], b"    bool returned;", b"    bool returned, admitted;")
    runner = replace(runner, b'#include "loom_launcher_confirm.inc"',
        b'#include "loom_launcher_confirm.inc"\n#include "loom_launcher_control_lua.inc"')
    runner = replace(runner, b'    if (luaL_loadbufferx(vm, (const char *)loom_launcher_entry_504,',
        b'''    luaL_requiref(vm, "loom_launcher_control", loom506_lua_open, 0);
    lua_pop(vm, 1);
    if (luaL_loadbufferx(vm, (const char *)loom_launcher_entry_506,''')
    runner = replace(runner, b"sizeof(loom_launcher_entry_504)", b"sizeof(loom_launcher_entry_506)")
    runner = replace(runner, b"        if (out->lua_status == LUA_OK) {\n            out->lua_status = lua_pcall(vm, 0, 1, 0);",
        b"""        if (out->lua_status == LUA_OK) {
            s_resident_launcher.admitted = true;
            loom506_publish(LOOM506_LAUNCHER);
            out->lua_status = lua_pcall(vm, 0, 1, 0);""")
    runner = replace(runner, b"    s_resident_launcher.returned = true;",
        b"    s_resident_launcher.admitted = false;\n    s_resident_launcher.returned = true;")
    runner = replace(runner, b"    if (result != LOOM_OK) return out->result = result;",
        b"""    loom506_finish(result == LOOM_OK && out->vm_closed && out->lua_status == LUA_OK &&
                   out->outcome == LOOM_LAUNCHER_USER_EXIT);
    if (result != LOOM_OK) return out->result = result;""")
    files[RUNNER] = runner
    return base, stock, files
