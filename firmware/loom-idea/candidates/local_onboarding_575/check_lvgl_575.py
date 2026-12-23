"""Use frozen native LVGL to click actual Lua Settings entry points."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import os
import sys

import link_575 as code

CAND=Path(__file__).resolve().parent
sys.path.insert(0,str(CAND.with_name("idea_sta_budget_571")))
import budget_detail as detail
sys.path.pop(0)

def check(output):
    probe=detail.load_probe()
    trace=probe.t
    with TemporaryDirectory(prefix="loom575-native-settings-footer-") as tmp:
        work=Path(tmp)
        source=work/"assets"
        _,_,rows,assets=trace.baseline_568(source)
        (source/"api/ui.lua").write_bytes(probe.old.change.ui_kit(assets["api/ui.lua"]))
        pack=SimpleNamespace(PINS=tuple((n,v["bytes"],v["sha256"]) for n,v in rows.items()))
        code.patch_launcher(source,pack)
        preview,binary=trace.compile_host(work)
        base=(trace.CAND/"trace.lua").read_text()
        raw=code.replace(base,"function owner.pair_install_state() return 1 end",'''function owner.pair_install_state() return 1 end
local opened={}
function owner.open_local_setup(page) opened[#opened+1]=page; return true end''')
        raw=code.replace(raw,'''    press("gear",421,69,"Settings",true,true)
    press("page-motion-on"''','''    press("gear",421,69,"Settings",true,true)
    assert(#current.rows==3 and current.rows[3].label=="Pair Mac for Install")
    assert(#current.actions==3 and current.actions[2].label=="Wi-Fi" and current.actions[3].label=="AI Model")
    press("new-wifi",240,390,nil,true,true)
    assert(#opened==1 and opened[1]==0)
    press("new-ai-model",374,390,nil,true,true)
    assert(#opened==2 and opened[2]==1)
    press("page-motion-on"''')
        raw=raw.replace(',240,390,"Loom"',',96,390,"Loom"')
        fixture=work/"new_footer.lua"
        fixture.write_text(raw)
        out=work/"visual"
        out.mkdir()
        packages=out/"data/loom-os/packages"
        packages.mkdir(parents=True)
        for p in sorted((trace.PREP/"待测包").glob("*.json")):
            (packages/p.name).write_bytes(p.read_bytes())
        preview.host.run(binary,fixture,source,out,env={**os.environ,
                         "LOOM_PREVIEW_DATA":str(out/"data"),"LOOM_TRACE_569":"1"})
    output.write_text(json.dumps(dict(native_lvgl=True,exact_launcher_lua=True,
        settings_wifi_dispatch=0,settings_model_dispatch=1,
        pair_row_preserved=True,return_to_home=True,original_app_catalog_flow=True,
        esp_hmac_and_radio_mocked_not_device=True),indent=2)+"\n")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("new_report",type=Path)
    a=p.parse_args()
    if a.new_report.exists(): p.error("fresh output required")
    check(a.new_report)
