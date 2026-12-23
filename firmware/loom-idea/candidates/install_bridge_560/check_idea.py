"""Execute the newly built Lua snapshot in the existing native LVGL host harness."""
import importlib.util
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import build

def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    mod=importlib.util.module_from_spec(spec)
    sys.modules[name]=mod
    spec.loader.exec_module(mod)
    return mod

# Load host platform first; it uses its own local "overlay" module.
load("pack_runtime",build.CAND.parents[1]/"tools/pack_runtime_candidate.py")
preview=load("preview514_560",build.CAND.with_name("app_lifecycle_514")/"preview.py")
import json
static=json.loads(build.pin(build.PRIOR/"SYSTEM-ASSETS.json",build.MANIFEST_SHA))["files"]
with TemporaryDirectory(prefix="loom-560-idea-host-") as tmp:
    work=Path(tmp).resolve()
    binary=preview.compile_host(work)
    assets=work/"assets"
    build.materialize(assets,static)
    data=work/"data"
    preview.pack(build.ROOT/"examples/org.loom-os.hello",data/"loom-os/packages")
    preview.host.run(binary,build.CAND/"test_idea.lua",assets,work,
                     env={**os.environ,"LOOM_PREVIEW_DATA":str(data)})
