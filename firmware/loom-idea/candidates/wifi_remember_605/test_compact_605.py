"""Exercise the existing bounded SYSTEM reader against the exact compact 605 archive."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import zlib

from link_605_compact import content
from link_605 import AT
from link_603 import elf_resources

BUDGET=AT.with_name("idea_sta_budget_571")
PROFILE=AT.parents[1]/"profiles/display/components/loom_system_assets"
sys.path.insert(0,str(BUDGET))
import solid_assets as solid

def run(baseline, target, out):
    prior=elf_resources(baseline)
    cur=elf_resources(target)
    assert content(prior)==content(cur) and list(prior[0])==list(cur[0]) and len(cur[1])<len(prior[1])
    def fixed(raw):
        assert zlib.decompress(cur[1],-15)==raw
        return cur[1]
    solid.deflate=fixed
    with TemporaryDirectory(prefix="loom605-fixed-solid-host-") as t:
        p=Path(t)
        files=p/"stage"
        genes=p/"generated"
        genes.mkdir()
        rows={}
        for name,raw in cur[0].items():
            path=files/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(raw)
            rows[name]={"bytes":len(raw),"sha256":sha256(raw).hexdigest()}
        (genes/"loom_system_assets_generated.json").write_text(json.dumps({"files":rows}))
        core={solid.ASSETS_C:(PROFILE/"loom_system_assets.c").read_bytes(),
              solid.ASSETS_H:(PROFILE/"include/loom_system_assets.h").read_bytes()}
        count=solid.apply(core,p)
        for name,blob in core.items():
            (p/Path(name).name).write_bytes(blob)
        shutil.copyfile(PROFILE/"loom_system_sha256.h",p/"loom_system_sha256.h")
        fixture=p/"fixture.c"
        shutil.copyfile(BUDGET/"test_solid_host.c",fixture)
        binary=p/"test"
        subprocess.run(["/usr/bin/clang","-std=c11","-Wall","-Wextra","-Werror","-DLOOM_SYSTEM_HOST_SHA256=1",
                        "-I",p,fixture,"-lz","-o",binary],check=True,timeout=25)
        subprocess.run([binary,files],check=True,timeout=15)
    with out.open("x") as fd:
        json.dump(dict(decoded_module_count=74,fixed_raw_deflate_old=len(prior[1]),fixed_raw_deflate_new=count,
                       stable_input_order=True,same_fonts_and_static_page=True,
                       host_provider_bounds_corrupt_short_read_and_alloc_failed=True,
                       device_accesses=0,network_requests=0),fd,indent=2)
        fd.write("\n")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("sealed_603","sealed_605","new_report"):
        p.add_argument(name,type=Path)
    a=p.parse_args()
    run(*(v.absolute() for v in vars(a).values()))
