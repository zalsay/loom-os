"""Host fault injection and wire checks. No transport is opened."""
import asyncio
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[4] / "tools")]
import overlay
import trace_reader as reader

BOOT = 0xfedcba9876543210
DEVICE, ELF = "a"*32, "b"*64


async def exchange(raw, names, **changes):
    class Hub:
        calls = 0

        async def rpc(self, device, service, method, payload, *, deadline_ms):
            assert (device, service, method, payload) == (DEVICE, 0x4c4f, 5, b"\x03")
            self.calls += 1
            return raw

    async def status(hub):
        row = dict(device_id=DEVICE, boot_id=BOOT, firmware_sha256=ELF, firmware_mode="normal",
                   crash_count=0, uptime_us=100+hub.calls)
        if hub.calls:
            row.update(changes)
        return row

    hub = Hub()
    result = await reader.read_trace(hub, status=status, gate=lambda: None, device=DEVICE,
                                     boot=BOOT, elf=ELF, modules=names)
    assert hub.calls == 1
    return result


def verify():
    base, stock, files = overlay.patches()
    modules = overlay.modules()
    db = "build/compile_commands.json"
    row, = (r for r in json.loads(stock.pinned(base / db, stock.SOURCES[db]))
            if r["file"] == str(base / overlay.MAIN))
    dirs = [Path(a[2:]) for a in shlex.split(row["command"]) if a.startswith("-I")]
    iris, = {d for d in dirs if (d / "esp_iris.h").exists()}
    common, = {d for d in dirs if (d / "esp_err.h").exists()}
    lua = base / "vendor/loom_frozen_components/georgik__lua"
    cfg = base / "build/config"
    ota, = (overlay.PROJECT/".deps").glob("esp-mosaico-utils-c5688aec*/mosaico-tools/components/esp_mosaico_app_recovery/iris_ota_support.c")
    recovery = ota.read_text().split("void iris_ota_support_start(void)", 1)[1].split("esp_iris_start()", 1)[0]
    assert recovery.count("esp_iris_rpc_register(") == 3
    main = files[overlay.MAIN].decode()
    parent = overlay.parent.patches()[2][overlay.MAIN].decode()
    assert main[main.index("void app_main(void)"):] == parent[parent.index("void app_main(void)"):]
    assert main.count("esp_iris_rpc_register(") == 1
    print("PASS RPC capacity: original 5 Loom + 3 official handlers; trace shares method 5", flush=True)
    stack, = re.findall(r"^#define CONFIG_LUA_MAXSTACK (\d+)$", (cfg/"sdkconfig.h").read_text(), re.M)
    with TemporaryDirectory(prefix="loom-524-host-") as tmp:
        w = Path(tmp).resolve()
        for path, data in files.items():
            if path.startswith("main/"):
                (w / Path(path).name).write_bytes(data)
        (w/"loom_launcher_handoff.h").write_text("")
        runner = files[overlay.RUNNER].decode()
        (w/"run_once.inc").write_text(runner[runner.index("int loom_launcher_run_once("):])
        headers = [w, lua/"include", lua/"lua", iris, common, cfg, base/"components/loom_control/include",
                   base/"components/esp_lvgl_present/include"]
        binary = w / "runner"
        subprocess.run(["/usr/bin/clang", "-std=c11", "-DMAKE_LIB", "-DCONFIG_LUA_MAXSTACK="+stack,
                        "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                        *(f"-I{d}" for d in headers), lua/"lua/onelua.c",
                        overlay.CAND/"test_trace.c", "-o", binary], check=True, timeout=35)
        stages = ("idle", "no_vm", "display_error", "bind_error", "setup_error", "setup_error",
                  "frame_rejected", "loop_error", "bad_return", "cleanup_error", "exited")
        for i, expected in enumerate(stages):
            raw = subprocess.check_output([binary, str(i)], timeout=4)
            result = asyncio.run(exchange(raw, modules))
            assert result["stage"] == expected, (i, result)
            if i == 3:
                assert result["native"] == -17
            if i in (4, 5, 7):
                assert result["lua_status"] == 2 and result["top"] == 1
                assert result["lua_type"] == (5 if i == 5 else 4)
                assert result["module_hint"] == (None if i == 5 else "main.lua")
                assert result["line_hint"] == {4: 2, 5: 0, 7: 1}[i]
            if i == 6:
                assert result["lua_status"] == 0
        for blob, change in [(raw[:-1], {}), (raw+b"x", {}), (b"\2"+raw[1:], {}),
                             (raw[:4]+bytes(8)+raw[12:], {}), (raw, dict(boot_id=BOOT-1)),
                             (raw, dict(firmware_sha256="c"*64)), (raw, dict(device_id="d"*32)),
                             (raw, dict(uptime_us=99)), (raw, dict(stale=True))]:
            try:
                asyncio.run(exchange(blob, modules, **change))
            except ValueError:
                continue
            raise AssertionError("invalid receipt accepted")
    print("PASS generated Runner + real Lua + Iris codec: 11 cases; rejected 9 invalid host receipts", flush=True)
    return stages


if __name__ == "__main__":
    if sys.flags.optimize:
        raise SystemExit("assertions required")
    verify()
