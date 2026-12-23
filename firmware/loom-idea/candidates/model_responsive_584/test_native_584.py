"""Compile actual LVGL and the 584 native editor with synthetic storage/RTOS."""
import argparse
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

CAND=Path(__file__).resolve().parent
BASE=CAND.with_name("local_onboarding_575")
sys.path.insert(0,str(CAND.with_name("idea_sta_budget_571")))
import budget_detail

def run(output):
    p=budget_detail.load_probe()
    t,_,_=p.old.b562.native_base()
    base,_,_=t["overlay"].patches()
    vendor=base/"vendor/loom_frozen_components"
    lvgl=vendor/"lvgl__lvgl"; lua=vendor/"georgik__lua"
    stk,=re.findall(r"^#define CONFIG_LUA_MAXSTACK ([1-9][0-9]*)$", (base/"build/config/sdkconfig.h").read_text(),re.M)
    src=list(sorted((lvgl/"src").rglob("*.c")))+[lua/"lua/onelua.c", CAND/"native_model_fixture.c"]
    flags=("/usr/bin/clang","-std=c11","-O0","-DLV_CONF_SKIP=1","-DLV_COLOR_DEPTH=16",
           "-DLV_DPI_DEF=130","-DLV_MEM_SIZE=1048576","-DLV_USE_THEME_DEFAULT=1","-DMAKE_LIB",f"-DCONFIG_LUA_MAXSTACK={stk}",
           "-I",str(lvgl),"-I",str(lua/"lua"),"-I",str(lua/"include"),"-I",str(BASE))
    with TemporaryDirectory(prefix="loom584-native-lvgl-") as d:
        p=Path(d)
        def one(pair):
            i,path=pair
            obj=p/f"{i}.o"
            subprocess.run([*flags,"-c",str(path),"-o",str(obj)],timeout=30,check=True)
            return str(obj)
        with ThreadPoolExecutor(max_workers=6) as pool:
            objects=list(pool.map(one,enumerate(src)))
        executable=p/"fixture"
        subprocess.run(["/usr/bin/clang",*objects,"-o",str(executable)],timeout=30,check=True)
        report=subprocess.check_output([str(executable)],text=True,timeout=8)
    with output.open("x") as f: f.write(report)
    print(report,end="")
if __name__=="__main__":
    cli=argparse.ArgumentParser(); cli.add_argument("report",type=Path)
    run(cli.parse_args().report)
