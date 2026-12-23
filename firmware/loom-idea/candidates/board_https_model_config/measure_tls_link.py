"""Offline S31 sizing, with no flow calling HTTPS or touching a board."""
import argparse
import json
from pathlib import Path
import shlex
import subprocess
import sys

AT=Path(__file__).resolve().parent
FW=AT.parents[1]
for rel in (AT.name,"wifi_remember_605","loom_setup_theme_603","local_setup_display_lock_594",
            "idle_cleanup_588","model_no_selftest_587","idea_sta_budget_571"):
    sys.path.insert(0,str(AT.parent/rel))
import link_605_compact
import pack_overlay


def measure(a):
    old_run=subprocess.run
    c_build=FW/"build"
    compile_db=json.loads((c_build/"compile_commands.json").read_bytes())
    hs=next(r for r in compile_db if r["file"].endswith("/esp_https_server/src/https_server.c"))
    extra_includes=[x for x in shlex.split(hs["command"]) if x.startswith("-I")]
    asset_overlay_calls=0
    route_overlay_calls=0
    official_links=0
    def run(argv,*args,**kwargs):
        nonlocal asset_overlay_calls,route_overlay_calls,official_links
        if isinstance(argv,(list,tuple)) and argv:
            name=Path(argv[0]).name
            if name=="riscv32-esp-elf-g++" and any(str(v).endswith("/504.map") and str(v).startswith("-Wl,--Map=") for v in argv):
                official_links+=1
                if official_links!=1 or not any(str(v).endswith("/libesp_https_server.a") for v in argv):
                    raise ValueError("wrong actual SDK link")
                argv=[*argv[:1],"-Wl,--undefined=httpd_ssl_start","-Wl,--undefined=httpd_ssl_stop",*argv[1:]]
            if a.external and name=="riscv32-esp-elf-gcc" and len(argv)>4 and argv[-2]=="-c":
                target=Path(argv[-1])
                if str(target).endswith("/s31/components/loom_system_assets/loom_system_assets.c"):
                    asset_overlay_calls+=1
                    pack_overlay.patch_provider(target.parent,a.system_pack)
                elif str(target).endswith("/s31/main/loom_platform_display.c"):
                    route_overlay_calls+=1
                    html=(AT/"model_config.html").read_bytes()
                    with target.open("a") as f:
                        f.write('\n#include "model_submit.inc"\n#include "config_request.inc"\n#include "esp_config_listener.inc"\n')
                        f.write('__attribute__((used,retain)) static const char l616_page_capacity[]={' +
                                ",".join(str(b) for b in html)+ "};\n")
                        f.write('''__attribute__((used,retain)) static const struct {
  esp_err_t (*start)(esp_netif_t *,const loom_https_vetted_setup *);
  esp_err_t (*stop)(void);
  l616_commit_result (*run_in_worker)(const char *,size_t);
} l616_route_capacity = {loom_https_start,loom_https_stop,loom_form_submit};
''')
                    argv=[*argv[:-4],*extra_includes,"-I"+str(AT),
                          "-I"+str(AT.with_name("browser_model_commit")),
                          # Compile the gated route code only; stock X.509 archive
                          # is unmodified, so this is not an enablement proof.
                          "-DCONFIG_MBEDTLS_HAVE_TIME_DATE=1",*argv[-4:]]
        return old_run(argv,*args,**kwargs)
    subprocess.run=run
    try:
        link_605_compact.build(a.sta_map,a.elf575,a.elf587,a.elf588,a.elf594,a.elf603,
                               a.system_pack,a.fresh_output)
    except (AssertionError,ValueError) as error:
        # The immutable external-pack case necessarily fails the standard
        # embedded-stream extraction check, after the actual link and receipt.
        if not (a.external and all((a.fresh_output/f).is_file()
                                    for f in ("sta.elf","sta.map","STA-BUDGET.json","COMBINED-BUDGET.json"))):
            raise
        print("Not an embedded 605 release; external variant:",str(error))
    finally:
        subprocess.run=old_run
    expected=1 if a.external else 0
    assert official_links==1 and asset_overlay_calls==expected and route_overlay_calls==expected
    print("COMPLETE offline only; no device state or trust provisioning touched")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("sta_map","elf575","elf587","elf588","elf594","elf603","system_pack","fresh_output"):
        p.add_argument(name,type=lambda a:Path(a).absolute())
    p.add_argument("--external",action="store_true")
    measure(p.parse_args())
