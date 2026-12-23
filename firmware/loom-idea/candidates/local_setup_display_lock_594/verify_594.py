"""Verify full 594 target image, unchanged merged resources and native display-bound entry."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import shlex
import subprocess

from link_594 import OLD_ELF, PREV, exact, elf_resources

RECIPE_PIN="fe9229fe44645b099eadcb04a9b62a15455f9b97dc48aea57b09d4b82e5f7604"

def verify(build, elf587, elf588, report, payload):
    elf=build/"sta.elf"
    exact(elf588,OLD_ELF)
    assert elf_resources(elf) == elf_resources(elf588)
    recipe=PREV/"verify_588.py"
    checked=dict(__name__="verify_588_for_594",__file__=str(recipe))
    exec(compile(exact(recipe,RECIPE_PIN),recipe,"exec"),checked)
    from test_native_588 import budget_detail
    p=budget_detail.load_probe()
    t,_,_=p.old.b562.native_base()
    stock,_,_=t["overlay"].patches()
    commands=json.loads((stock/"build/compile_commands.json").read_text())
    main,=(r for r in commands if r["file"]==str(stock/"main/main.c"))
    tool=Path(shlex.split(main["command"])[0]).with_name("riscv32-esp-elf-objdump")
    def body(path,name):
        asm=subprocess.check_output([tool,"--disassemble="+name,path],text=True,timeout=12)
        assert f"<{name}>:" in asm
        return asm
    before=body(elf588,"m575_lua_settings")
    after=body(elf,"m575_lua_settings")
    protect=body(elf,"m594_open_locked")
    assert "<display_service_session_lock>" not in before and "<lv_obj_create>" in before
    calls=("<display_service_session_lock>","<display_service_session_display>",
           "<lv_display_get_layer_top>","<m594_open_locked>","<display_service_session_unlock>")
    assert all(after.count(n)==1 for n in calls)
    # RA return from the timeout/invalid-page branch may be emitted out of line.
    # The successfully admitted path still has setup and unwind in that order.
    assert after.index(calls[0])<after.index(calls[3])<after.index(calls[4])
    assert "<lv_obj_create>" not in after and "<lv_obj_create>" in protect
    assert not re.search(r"<esp_wifi_(?:init|start|connect)>|<m575_(?:connect|wifi_init)>",after+protect)
    checked["verify"](build,elf587,report,payload)
    verified=json.loads(report.read_text())
    assert verified["fits_main_app"] and verified["standalone_model_selftest"] is False
    assert verified["compiled_local_encrypted_save"] and not verified["flashed"]
    verified.update(baseline_588_elf_sha256=OLD_ELF,unchanged_588_embedded_assets=74,
                    native_setup_entry_display_session_lock=True, opens_bound_display_layer=True,
                    no_wifi_start_in_page_opening=True, actual_device_reset_cause_proven=False)
    report.write_text(json.dumps(verified,indent=2)+"\n")

if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for name in ("build","elf587","elf588","new_report","new_payload"):
        cli.add_argument(name,type=Path)
    a=cli.parse_args()
    if a.new_report.exists() or a.new_payload.exists():
        cli.error("fresh outputs required")
    verify(*(x.absolute() for x in vars(a).values()))
