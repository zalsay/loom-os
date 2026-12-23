"""Compile every pinned SYSTEM Lua file with the real pinned Lua 5.5 host."""
from pathlib import Path
import subprocess
import tempfile
import sys


ROOT = Path(__file__).resolve().parents[4]
BASE = ROOT / "firmware/loom-idea/.deps/display-build-496-stable-display"
VENDOR = BASE / "vendor/loom_frozen_components/georgik__lua"
sys.path.insert(0, str(ROOT / "firmware/loom-idea/tools"))
import pack_runtime


def array(name, data):
    rows = [", ".join(f"0x{value:02x}" for value in data[i:i + 16])
            for i in range(0, len(data), 16)]
    return f"static const unsigned char {name}[] = {{\n" + ",\n".join(rows) + "\n};\n"


def run():
    manifest = pack_runtime.collect()["files"]
    with tempfile.TemporaryDirectory(prefix="loom-516-entry-") as temporary:
        work = Path(temporary)
        rows, body = [], []
        for index, name in enumerate(sorted(manifest)):
            data = (pack_runtime.ROOT / name).read_bytes()
            body.append(array(f"asset{index}", data))
            rows.append(f'{{"/system/{name}", asset{index}, sizeof(asset{index})}}')
        (work / "assets.inc").write_text(
            "".join(body) +
            "typedef struct { const char *path; const unsigned char *data; size_t size; } asset_record_t;\n"
            "static const asset_record_t assets[] = {" + ",".join(rows) + "};\n"
        )
        (work / "verify.c").write_text(r'''#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "lua.h"
#include "lauxlib.h"
#include "lualib.h"
#include "assets.inc"
int main(void) {
    lua_State *L = luaL_newstate(); assert(L);
    for (size_t i = 0; i < sizeof(assets) / sizeof(assets[0]); ++i) {
        const unsigned char *data = assets[i].data; size_t size = assets[i].size;
        if (size >= 3 && data[0] == 0xef && data[1] == 0xbb && data[2] == 0xbf) { data += 3; size -= 3; }
        int result = luaL_loadbufferx(L, (const char *)data, size, assets[i].path, "t");
        if (result != LUA_OK) { fprintf(stderr, "%s: %s\n", assets[i].path, lua_tostring(L, -1)); return 1; }
        lua_pop(L, 1);
    }
    printf("PASS %zu SYSTEM Lua chunks compiled\n", sizeof(assets) / sizeof(assets[0])); lua_close(L); return 0;
}
''')
        binary = work / "verify"
        subprocess.run([
            "/usr/bin/clang", "-std=c11", "-O1", "-Werror", "-Wall", "-Wextra", "-DMAKE_LIB",
            "-DCONFIG_LUA_MAXSTACK=1000000",
            "-I" + str(VENDOR / "lua"), "-I" + str(VENDOR / "include"),
            str(work / "verify.c"), str(VENDOR / "lua/onelua.c"), "-o", str(binary),
        ], check=True, timeout=40)
        result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=20)
        print(result.stdout, end="")
        print(result.stderr, end="")
        result.check_returncode()
    print("PASS 516 Runtime entry gate; device requests: 0")


if __name__ == "__main__":
    run()
