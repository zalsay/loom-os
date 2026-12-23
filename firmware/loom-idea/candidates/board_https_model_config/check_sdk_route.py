"""Cross-compile only; explicitly cannot prove an SDK with dates linked."""
import argparse
import json
from pathlib import Path
import shlex
import subprocess
from tempfile import TemporaryDirectory

AT=Path(__file__).resolve().parent
FW=AT.parents[1]
SRC=r'''
#include "model_profile_575.h"
extern int m575_key_id(void);
extern bool m575_save(const m575_profile_t *);
extern int m575_load(m575_profile_t *);
#include "model_submit.inc"
#include "config_request.inc"
#include "esp_config_listener.inc"
esp_err_t stack_start(esp_netif_t *sta,const loom_https_vetted_setup *s) { return loom_https_start(sta,s); }
esp_err_t stack_stop(void) { return loom_https_stop(); }
l616_commit_result worker_test(const char *b,size_t n) { return loom_form_submit(b,n); }
'''


def check(out):
    db=json.loads((FW/"build/compile_commands.json").read_bytes())
    hs=next(r for r in db if r["file"].endswith("/esp_https_server/src/https_server.c"))
    ws=next(r for r in db if r["file"].endswith("/esp_wifi/src/wifi_init.c"))
    command=shlex.split(hs["command"])
    assert command[-4]=="-o" and command[-2]=="-c"
    extras=[v for v in shlex.split(ws["command"]) if v.startswith("-I")]
    cmd=[v if v!="-Og" else "-Oz" for v in command[:-4]]
    flags=[*cmd,*extras,"-I"+str(AT),"-I"+str(AT.with_name("local_onboarding_575")),
           "-I"+str(AT.with_name("browser_model_commit")),"-Wall","-Wextra","-Werror"]
    with TemporaryDirectory(prefix="loom-dormant-route-target-") as d:
        d=Path(d); src=d/"probe.c"; obj=d/"probe.o"
        src.write_text(SRC)
        args=["-o",obj,"-c",src]
        p=subprocess.run([*flags,*args],capture_output=True,text=True,timeout=25,cwd=hs["directory"])
        assert p.returncode!=0 and "X.509 validity date verification" in p.stderr
        subprocess.run([*flags,"-DCONFIG_MBEDTLS_HAVE_TIME_DATE=1",*args],check=True,
                       timeout=25,cwd=hs["directory"])
        size=Path(cmd[0]).with_name("riscv32-esp-elf-size")
        sections=subprocess.check_output([size,"-A",obj],text=True,timeout=8)
        measured={row[0]:int(row[1]) for line in sections.splitlines() if len(row:=line.split())==3
                  and (row[0].startswith(".text.") or row[0].startswith(".rodata."))}
    report=dict(
        baseline_sdk_without_dates_rejected=True, gated_route_object_compiles_for_s31=True,
        stack_with_date_check_actually_built_and_linked=False, scope="compile-only; no SDK change",
        sections=measured, grouped_code_and_flash_constants_bytes=sum(measured.values()),
        hardware_touches=0, firmware_writes=0,
    )
    with out.open("x") as f:
        print(json.dumps(report,indent=2),file=f)
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("new_report",type=Path)
    check(p.parse_args().new_report)
