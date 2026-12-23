"""Host verification: exact native pair/storage overlay with private temp record."""
import json
from pathlib import Path
import re
import shlex
import subprocess
from tempfile import TemporaryDirectory
import build

b,_,_=build.b562.native_base()
base,_,old=b["overlay"].patches()
p=build.b565.patches
files=build.fix.native(p.native(build.b562.changes.native(old)))
lua=base/"vendor/loom_frozen_components/georgik__lua"
db=json.loads((base/"build/compile_commands.json").read_bytes())
row,=(item for item in db if item["file"]==str(base/"main/main.c"))
includes=[Path(arg[2:]) for arg in shlex.split(row["command"]) if arg.startswith("-I")]
iris,={p for p in includes if (p/"esp_iris.h").is_file()}
common,={p for p in includes if (p/"esp_err.h").is_file()}
cfg=base/"build/config"
stack,=re.findall(r"^#define CONFIG_LUA_MAXSTACK ([1-9][0-9]*)$",(cfg/"sdkconfig.h").read_text(),re.M)
with TemporaryDirectory(prefix="loom-566-native-") as tmp:
    work=Path(tmp)
    for name in (p.H,p.C,p.BIND,p.TRUST,build.fix.STORE):
        (work/Path(name).name).write_bytes(files[name])
    binary=work/"native-test"
    subprocess.run(["/usr/bin/clang","-std=c11","-DMAKE_LIB",f"-DCONFIG_LUA_MAXSTACK={stack}",
        f'-DL566_PATH="{work / "private-auth"}"',"-I",work,"-I",lua/"include","-I",lua/"lua",
        "-I",iris,"-I",common,"-I",cfg,lua/"lua/onelua.c",build.CAND/"test_native.c","-o",binary],
        check=True,timeout=45)
    subprocess.run([binary],check=True,timeout=10)
