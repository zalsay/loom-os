"""Run only the Launcher heap and startup trace scenarios relevant to 526."""
import json
from pathlib import Path
import re
import shlex
from struct import pack
import subprocess
from tempfile import TemporaryDirectory

import overlay
from read_heap_trace import decode, legacy

BOOT = 0xfedcba9876543210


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
    stack, = re.findall(r"^#define CONFIG_LUA_MAXSTACK (\d+)$", (cfg / "sdkconfig.h").read_text(), re.M)

    with TemporaryDirectory(prefix="loom-526-host-") as tmp:
        work = Path(tmp).resolve()
        for path, data in files.items():
            if path.startswith("main/"):
                (work / Path(path).name).write_bytes(data)
        runner = files[overlay.RUNNER].decode()
        start = runner.index("int loom_launcher_run_once(")
        (work / "run_once.inc").write_text(runner[start:])
        (work / "loom_launcher_handoff.h").write_text("")
        (work / "esp_heap_caps.h").write_text("""#pragma once
#include <stddef.h>
#include <stdint.h>
#define MALLOC_CAP_INTERNAL 1
#define MALLOC_CAP_SPIRAM 2
#define MALLOC_CAP_8BIT 4
typedef struct {size_t total_free_bytes, largest_free_block;} multi_heap_info_t;
void *heap_caps_realloc(void *ptr, size_t bytes, uint32_t caps);
void heap_caps_free(void *ptr);
void heap_caps_get_info(multi_heap_info_t *out, uint32_t caps);
""")
        fixture = (overlay.PREVIOUS / "test_trace.c").read_text()
        for old, new in (
            ('#include "loom_trace_lua.inc"', '#include "loom_launcher_heap.inc"\n#include "test_heap.inc"\n#include "loom_trace_lua.inc"'),
            ('static lua_State *loom_launcher_new_vm(void) { return scenario==1 ? NULL : luaL_newstate(); }',
             runner[runner.index("static lua_State *loom_launcher_new_vm("):start].rstrip().replace(
                 "lua_State *vm = loom_launcher_bootstrap();",
                 "lua_State *vm = scenario == 1 ? NULL : loom_launcher_bootstrap();")),
            ("    luaL_openlibs(vm);", """    luaL_openlibs(vm);
    if (scenario == 11) {
        static const char data[2048];
        fail_heap = true;
        lua_pushlstring(vm, data, sizeof(data));
        abort();
    }"""),
            ("    scenario=atoi(argv[1]);", "    check_contract();\n    scenario=atoi(argv[1]);"),
            ("assert(frames==(scenario>=6));", "assert(frames==(scenario==10));\n"
             "        if (scenario != 1) assert(heap_calls > 5 && heap_frees > 1);"),
            ("    assert(fwrite(buf,1,n,stdout)==n);", """    assert(fwrite(buf,1,n,stdout)==n);
    uint8_t ext[56];
    q=4;
    assert(loom_trace_query(&r));
    assert(loom_trace_rpc(&r,ext,55,&n,NULL)==ESP_ERR_INVALID_SIZE && !n);
    assert(loom_trace_rpc(&r,ext,56,&n,NULL)==ESP_OK && n==56);
    assert(fwrite(ext,1,n,stdout)==n);"""),
        ):
            if fixture.count(old) != 1:
                raise ValueError("524 host fixture changed")
            fixture = fixture.replace(old, new, 1)
        (work / "test_trace.c").write_text(fixture)
        headers = (work, overlay.CAND, lua / "include", lua / "lua", iris, common, cfg,
                   base / "components/loom_control/include", base / "components/esp_lvgl_present/include")
        binary = work / "runner"
        subprocess.run(["/usr/bin/clang", "-std=c11", "-DMAKE_LIB", "-DCONFIG_LUA_MAXSTACK=" + stack,
                        "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                        *(f"-I{d}" for d in headers), lua / "lua/onelua.c",
                        work / "test_trace.c", "-o", binary], check=True, timeout=30)
        checked = {}
        for scenario, stage in ((1, "no_vm"), (10, "exited"), (11, "setup_error")):
            raw = subprocess.check_output([binary, str(scenario)], timeout=4)
            normalized = legacy.decode(raw[:36], BOOT, modules)
            result = decode(raw[36:], BOOT, modules)
            heap = result.pop("heap")
            assert result == normalized and result["stage"] == stage
            assert (heap is None) == (scenario == 10)
            if heap is not None:
                assert (heap["internal_free"], heap["internal_largest"]) == (25000, 2048)
                assert (heap["psram_free"], heap["psram_largest"]) == (100000, 45000)
                assert (heap["failed_bytes"] is None) == (scenario == 1)
            if scenario == 11:
                assert result["lua_status"] == 4 and heap["failed_bytes"] >= 2048
            checked[stage] = dict(result, heap=heap)
        extended = raw[36:]
        for bad, expected_boot in ((extended[:-1], BOOT), (extended, BOOT + 1),
                                   (extended[:2] + b"\0" + extended[3:], BOOT),
                                   (extended[:44] + pack("<I", 30000) + extended[48:], BOOT)):
            try:
                decode(bad, expected_boot, modules)
            except ValueError:
                continue
            raise AssertionError("accepted invalid heap trace")
    print("PASS Lua PSRAM allocate/grow/shrink/free; real Lua OOM before first frame; 3/4 wire compatibility", flush=True)
    return dict(passed=True, simulated_heap=True, scenarios=checked, rejected_traces=4, device_requests=0)
