"""Verify fixed NAND paths, fail-before-mount behavior and all original bytes offline."""
import argparse
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import nand_assets_572 as nand

CAND=Path(__file__).resolve().parent
BUDGET=CAND.with_name("idea_sta_budget_571")


def test(out):
    sys.path.insert(0,str(BUDGET))
    try:
        import budget_detail as detail
    finally:
        sys.path.remove(str(BUDGET))
    p=detail.load_probe()
    with TemporaryDirectory(prefix="loom572-local-nand-fixture-") as tmp:
        work=Path(tmp).resolve()
        stage=work/"stage"
        _, _, _, assets=p.t.baseline_568(stage)
        assets["api/ui.lua"]=p.old.change.ui_kit(assets["api/ui.lua"])
        (stage/"api/ui.lua").write_bytes(assets["api/ui.lua"])
        meta={name:dict(bytes=len(body),sha256=nand.sha(body)) for name,body in assets.items()}
        (work/"generated").mkdir()
        (work/"generated/loom_system_assets_generated.json").write_text(json.dumps(dict(files=meta)))
        profile=CAND.parents[1]/"profiles/display/components/loom_system_assets"
        state, _, _ = p.old.b562.native_base()
        _, _, source = state["overlay"].patches()
        platform=source[nand.PLATFORM]
        files={
            nand.SOURCE: (profile/"loom_system_assets.c").read_bytes(),
            nand.HEADER: (profile/"include/loom_system_assets.h").read_bytes(),
            nand.PLATFORM: platform,
        }
        nand.apply(files,work)
        boot=files.pop(nand.PLATFORM).decode()
        assert boot.index("loom_storage_init()") < boot.index("loom_system_prepare()") < boot.index("loom_system_vfs_init()")
        start=boot.index("    /* NAND availability")
        end=boot.index("    err = claw_cap_init();",start)
        (work/"boot_gate_572_fixture.inc").write_text(boot[start:end])
        for n,raw in files.items():
            (work/Path(n).name).write_bytes(raw)
        shutil.copyfile(profile/"loom_system_sha256.h",work/"loom_system_sha256.h")
        fixture=work/"check"
        subprocess.run(["/usr/bin/clang","-std=c11","-Wall","-Wextra","-Werror",
                        "-I",work,CAND/"test_nand_host.c","-o",fixture],check=True,timeout=25)
        package=work/"external-system"
        record=json.loads((package/"BUNDLE.json").read_text())
        valid=package/record["file"]
        original=valid.read_bytes()
        assert len(original)==341517 and nand.sha(original)==record["sha256"]
        invalid=work/"bad-path"
        invalid.mkdir()
        cases={"missing": invalid/"absent",
               "valid": valid, "oom": valid, "nonregular": invalid}
        older=invalid/"prior-version-designated-name"
        older.parent.joinpath("system-" + "0"*64 + ".bin").write_bytes(original)
        cases["other-release-present"]=older
        for name,data in (("short",original[:-1]),("large",original+b"\x00"),
                          ("same-size-corrupt", original[:-1]+bytes([original[-1]^1]))):
            artifact=invalid/name
            artifact.write_bytes(data)
            cases[name]=artifact
        link=invalid/"symlink"
        link.symlink_to(valid)
        cases["symlink"]=link
        for case, file in cases.items():
            subprocess.run([fixture,case,file,stage],check=True,timeout=7)
        assert valid.read_bytes()==original
        result=dict(asset_bytes=len(original),bundle_sha256=nand.sha(original),verified_assets=74,
             cases=list(cases), boot_gate="exact source fixture; only exact complete verified bundle permits SYSTEM VFS",
             valid_path_non_ota_storage_mutations=0, previous_release_bundle_not_used=True,
             automatic_recovery_tested_on_device=False, devices_accessed=0)
        out.write_text(json.dumps(result,indent=2)+"\n")
        print(json.dumps(result,indent=2),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("new_report",type=Path)
    a=p.parse_args()
    if a.new_report.exists():
        p.error("new report path required")
    test(a.new_report)
