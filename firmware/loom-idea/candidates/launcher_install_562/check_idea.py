"""Reproduce 560 and validate 562 on the real native LVGL host renderer."""
import importlib.util
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import fix

CAND=Path(__file__).resolve().parent
ROOT=CAND.parents[3]
PREV=CAND.with_name("install_bridge_560")
PREP=ROOT/"copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录/2026-12-18-ep04-idea-558-a5-prep"


def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    mod=importlib.util.module_from_spec(spec)
    sys.modules[name]=mod
    spec.loader.exec_module(mod)
    return mod

sys.path.insert(0,str(PREV))
previous=load("sealed_build_560",PREV/"build.py")
sys.path.pop(0)
load("pack_runtime",CAND.parents[1]/"tools/pack_runtime_candidate.py")
preview=load("preview514_562",CAND.with_name("app_lifecycle_514")/"preview.py")

import json
static=json.loads(previous.pin(previous.PRIOR/"SYSTEM-ASSETS.json",previous.MANIFEST_SHA))["files"]
with TemporaryDirectory(prefix="loom-562-idea-host-") as tmp:
    work=Path(tmp).resolve()
    binary=preview.compile_host(work)
    for version in ("560","562"):
        assets=work/("assets-"+version)
        previous.materialize(assets,static)
        if version=="562":
            for name,fn in (("ui/launcher.lua",fix.launcher),("api/ui.lua",fix.kit)):
                path=assets/name
                path.write_bytes(fn(path.read_bytes()))
        data=work/("data-"+version)
        packages=data/"loom-os/packages"
        packages.mkdir(parents=True)
        for source in sorted((PREP/"待测包").glob("*.json")):
            shutil.copyfile(source,packages/source.name)
        preview.host.run(binary,CAND/"test_idea.lua",assets,work,
                         env={**os.environ,"LOOM_PREVIEW_DATA":str(data),"LOOM_UI_VERSION":version})
