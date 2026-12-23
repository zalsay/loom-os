"""Render the exact 562 and 565 owner UI in the pinned LVGL host."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import build
import patches

CAND=build.CAND
PREP=build.ARCH.with_name("2026-12-18-ep04-idea-558-a5-prep")

def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    mod=importlib.util.module_from_spec(spec)
    sys.modules[name]=mod
    spec.loader.exec_module(mod)
    return mod

def check(out):
    load("pack_runtime",CAND.parents[1]/"tools/pack_runtime_candidate.py")
    preview=load("llvm_565_preview",CAND.with_name("app_lifecycle_514")/"preview.py")
    b=build.b562
    old=json.loads(b.pin(b.PRIOR/"SYSTEM-ASSETS.json",b.MANIFEST_SHA))["files"]
    base_assets=json.loads(build.pin(build.ARCH/"SYSTEM-ASSETS.json",build.ASSETS_PIN))["files"]
    with TemporaryDirectory(prefix="loom-565-host-") as tmp:
        work=Path(tmp).resolve()
        binary=preview.compile_host(work)
        for version in ("562","565"):
            folder=work/("assets-"+version)
            for name in old:
                raw=build.body_562(name,old)
                assert base_assets[name]==dict(bytes=len(raw),sha256=build.sha(raw))
                if version=="565":
                    patch={"ui/launcher.lua":patches.launcher,"core/ui_runtime.lua":patches.runtime,
                           "main.lua":patches.entry}.get(name)
                    if patch: raw=patch(raw)
                dest=folder/name
                dest.parent.mkdir(parents=True,exist_ok=True)
                dest.write_bytes(raw)
            data=work/("data-"+version)
            packages=data/"loom-os/packages"
            packages.mkdir(parents=True)
            for source in sorted((PREP/"待测包").glob("*.json")):
                shutil.copyfile(source,packages/source.name)
            preview.host.run(binary,CAND/"test_idea.lua",folder,work,
                             env={**os.environ,"LOOM_PREVIEW_DATA":str(data),"LOOM_UI_VERSION":version})
        header=b"P6\n480 480\n255\n"
        def rows(name):
            path=work/(name+".ppm")
            raw=path.read_bytes()
            assert raw.startswith(header) and len(raw)==len(header)+480*480*3
            return [raw[i:i+1440] for i in range(len(header),len(raw),1440)]
        old,new=rows("562-home"),rows("565-home")
        out.mkdir()
        preview.host.png(out/"562-home.png",old)
        preview.host.png(out/"565-home.png",new)
        preview.host.png(out/"565-match-code.png",rows("565-compare"))
        from collections import Counter
        for label, pic in (("562",old),("565",new)):
            print(label, Counter(pic[y][x*3:x*3+3].hex() for y in range(2,29) for x in range(200,450)).most_common(6),flush=True)
        # The strip is 32 pixels high. Keep its white title and literally
        # preserve the entire interactive Launcher region below it.
        assert old[32:]==new[32:]
        xs=range(200,450)
        assert any(old[y][3*x:3*x+3]!=b"\0\0\0" for y in range(2,29) for x in xs)
        assert all(new[y][3*x:3*x+3]==b"\0\0\0" for y in range(2,29) for x in xs)
        assert sum(r>230 and g>230 and b>230 for y in range(1,31) for r,g,b in zip(
            new[y][0:290:3],new[y][1:290:3],new[y][2:290:3]))>20
        print("PASS actual LVGL pixels: no bar fill; white system title and identical Launcher including gear")


if __name__=="__main__":
    p=argparse.ArgumentParser(); p.add_argument("new_output",type=Path)
    args=p.parse_args()
    if args.new_output.exists() or args.new_output.is_symlink(): p.error("new folder required")
    check(args.new_output.absolute())
