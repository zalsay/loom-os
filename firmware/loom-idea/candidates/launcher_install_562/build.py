"""Build 562 (Install menu fix) without mutating the sealed 560 or 556 snapshots."""
import argparse
import hashlib
import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import subprocess
import sys

import fix

CAND = Path(__file__).resolve().parent
sys.path.insert(0, str(CAND.with_name("install_bridge_560")))
try:
    import changes
finally:
    sys.path.pop(0)
ROOT = CAND.parents[3]
ARCHIVE = ROOT / "copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录"
PRIOR = ARCHIVE / "2026-12-18-ep04-idea-556-retained"
BASE = CAND.with_name("resident_runtime_556") / "build.py"
MANIFEST_SHA = "49a4d35206893017128382c5a0096c47afaf7c63f9522a18f41b126f8ee8df0b"
RESULT_SHA = "6de2efd38a52c5bc7947f70d5dac4ed3106fa41983bb5a7ea36e3bb1ca832845"
SEALED_IMAGE_SHA = "69fe4f356d717108708a6430949ab68ad578759b4fecbd34e6f85ef2e93cf863"
IMAGE = "loom-idea-562-main-app.bin"
PREVIOUS = ARCHIVE / "2026-12-18-ep04-idea-560-install-bridge-candidate"
PREV_ASSETS = "dcb0e455af54fff2a2cef32add60cce2094d4a19b3a0444b64d54ac05744a7fa"
PREV_RESULT = "ac036b00b3051dd31b35473c02987402626c540b4c9cc79e12ffea1ed463547a"
PREV_IMAGE = "5c3dd44acf851d3db37e626140385e95bf578071ff828c5d7d8f6a2bec506caf"


def sha(b): return hashlib.sha256(b).hexdigest()


def require(ok, message):
    if not ok: raise ValueError(message)


def pin(path, wanted):
    raw = path.read_bytes()
    require(not path.is_symlink() and sha(raw)==wanted, "sealed input changed: " + str(path))
    return raw


def native_base():
    b = runpy.run_path(str(BASE))
    static = json.loads(pin(PRIOR / "SYSTEM-ASSETS.json", MANIFEST_SHA))["files"]
    pack = b["link"].pack_runtime
    pack.PINS = tuple((k,v["bytes"],v["sha256"]) for k,v in static.items())
    return b,pack,static


def materialize(root, static):
    root.mkdir()
    for name, row in static.items():
        body = pin(ROOT / name, row["sha256"])
        require(len(body)==row["bytes"],"source size changed")
        if name == "main.lua": body = changes.main_lua(body)
        if name == "ui/launcher.lua": body = changes.launcher_lua(body)
        dest = root / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as f: f.write(body)


def build(output):
    b, pack, stock_assets = native_base()
    sdk, overlay, link, recipe_script = (b[k] for k in ("SDK","overlay","link","RECIPE"))
    prior = json.loads(pin(PRIOR / "RESULT.json", RESULT_SHA))
    pin(PRIOR / prior["file"], SEALED_IMAGE_SHA)
    pin(recipe_script, "b413157de169365e9e42626249fb78a494e22072cde9e94b2d4663563342373b")
    recipe_mod = overlay.load("recipe560", recipe_script)
    recipe_mod.checked(recipe_mod.PINS)
    recipe, layout, _ = recipe_mod.load_recipe()
    require(layout == prior["vibe_baseline"] and (recipe.MAIN, recipe.LIMIT) == (0x210000, 2031616),
            "retained partition/bootloader contract changed")
    recipe.toolchain_checks()
    base, stock, old_files = overlay.patches()
    require({k:sha(v) for k,v in old_files.items()} == prior["generated_sha256"],"556 C overlay drift")
    files = changes.native(old_files)
    changed_c = sorted(k for k in files if files[k] != old_files[k])
    require(set(changed_c) == {changes.H, changes.C, changes.BIND}, "unexpected native delta")
    previous = json.loads(pin(PREVIOUS / "RESULT.json", PREV_RESULT))
    prev_assets = json.loads(pin(PREVIOUS / "SYSTEM-ASSETS.json", PREV_ASSETS))["files"]
    require(previous["app"]["sha256"] == PREV_IMAGE and previous["vibe_baseline"] == layout,
            "560 retained layout changed")
    pin(PREVIOUS / "loom-idea-560-main-app.bin", PREV_IMAGE)
    with TemporaryDirectory(prefix="loom-562-app-") as temp:
        work = Path(temp).resolve()
        source = work / "verified-source"
        materialize(source, stock_assets)
        rows = {k: dict(bytes=(source/k).stat().st_size,sha256=sha((source/k).read_bytes())) for k in stock_assets}
        require(rows == prev_assets, "generated Lua does not match 560")
        for name, patch in (("ui/launcher.lua",fix.launcher),("api/ui.lua",fix.kit)):
            p = source/name
            raw = patch(p.read_bytes())
            p.write_bytes(raw)
            rows[name]=dict(bytes=len(raw),sha256=sha(raw))
        changed_lua = sorted(k for k in rows if rows[k] != prev_assets[k])
        require(set(changed_lua)=={"api/ui.lua","ui/launcher.lua"},"unexpected Lua delta")
        pack.PINS = tuple((k,v["bytes"],v["sha256"]) for k,v in rows.items())
        old_collect = pack.collect
        pack.collect = lambda root=source: old_collect(source if Path(root)==ROOT else root)
        overlay.ROOT = source
        overlay.patches = lambda: (base,stock,dict(files))
        link.link(work)
        elf = work / "s31" / (recipe.NAME + ".elf")
        target = work / IMAGE
        tool = [str(sdk), "-I", "-B", "-m", "esptool", "--chip", "esp32s31"]
        subprocess.run([*tool,"elf2image",*recipe.FLAGS,"-o",target,elf],timeout=15,check=True,cwd=work)
        raw = target.read_bytes()
        app = recipe_mod.image_info(recipe,target,elf,sha(elf.read_bytes()))
        info = subprocess.check_output([*tool,"image-info",target],timeout=10)
        require(b"(valid)" in info and app["partition"]=="main_app" and
                app["offset"]==recipe.MAIN and len(raw)<recipe.LIMIT,"invalid application-only build")
        from elftools.elf.elffile import ELFFile
        with elf.open("rb") as f:
            symbols = {s.name for s in ELFFile(f).get_section_by_name(".symtab").iter_symbols()
                       if s["st_shndx"] != "SHN_UNDEF"}
        require({"loom560_lua_arm","loom560_lua_disarm","loom560_lua_finish","rpc","loom_launcher_psram"} <= symbols,
                "expected USB-gated control or prior resident owner absent")
        for name,row in rows.items():
            require((source/name).read_bytes() in raw and bytes.fromhex(row["sha256"]) in raw,
                    "missing SYSTEM file "+name)
        require(b"loom-pkgs" in raw and b"Allow USB Install (45s)" in raw, "missing package boundary or opt-in")
        pin(PRIOR/prior["file"],SEALED_IMAGE_SHA)
        output.mkdir(mode=0o700)
        for name,data in ((IMAGE,raw),("image-info.txt",info),
                          ("SYSTEM-ASSETS.json",pack.manifest_bytes(pack.describe(rows)))):
            with (output/name).open("xb") as f: f.write(data)
        report = dict(candidate="562",sealed_556_unchanged=True,sealed_560_unchanged=True,app=app,vibe_baseline=layout,
            intended_partition="main_app",other_partition_artifacts=False,verified_embedded_assets=len(rows),
            modified_lua=changed_lua,modified_native=[],inherited_560_native=changed_c,device_requests=0,
            installed=False,deployment_ready=False)
        (output/"RESULT.json").write_text(json.dumps(report,indent=2)+"\n")
        print(json.dumps(report,indent=2))

if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("output",type=Path)
    args=p.parse_args()
    if args.output.exists() or args.output.is_symlink(): p.error("new output directory required")
    build(args.output.absolute())
