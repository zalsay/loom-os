"""Build 565 as app-only from exact 562 (no changes to previous build or hardware)."""
import argparse
import json
from importlib.util import spec_from_file_location, module_from_spec
from pathlib import Path
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory

import patches
CAND=Path(__file__).resolve().parent
sys.path.insert(0,str(CAND.with_name("launcher_install_562")))
base_spec=spec_from_file_location('loom_build_562',CAND.with_name('launcher_install_562')/'build.py')
b562=module_from_spec(base_spec)
base_spec.loader.exec_module(b562)
sys.path.pop(0)
ARCH=b562.ARCHIVE/"2026-12-18-ep04-idea-562-launcher-install-candidate"
RECEIPT="e1f8eebcb15d414d7dc645eabb62eb7e74b8bfd57a06205bef7889c0fc3d8c31"
IMAGE_PIN="0eb36ad9ce8682b0fa352d21d168d754fc7ff36c13b1570a35034f0ac3b07810"
ASSETS_PIN="7704fd554e91041f027713f6deb1be0fad8e31946e94b660302b397deab1ef64"
IMAGE="loom-idea-565-main-app.bin"
sha,pin,need=b562.sha,b562.pin,b562.require


def link_app(base,stock,files,work,source,overlay,pack):
    binding=pack.collect(source)
    stage=work/"stage"
    pack.copy_to(stage,source,binding)
    generated=work/"generated"
    real_collect=pack.collect
    pack.collect=lambda root=source: real_collect(source if Path(root)==b562.ROOT else root)
    pack.generate_embedded(stage,generated)
    provider="components/loom_system_assets/"
    for name in ("loom_system_assets.c","loom_system_sha256.h","include/loom_system_assets.h"):
        files[provider+Path(name).name]=(overlay.PROJECT/"profiles/display"/provider/name).read_bytes()
    header="loom_system_assets_generated.h"
    files[provider+header]=(generated/header).read_bytes()
    old=CAND.with_name("launcher_autostart_504")
    recipe=pin(old/"verify.py","6019d5f665a36ff5c700f9cc081e86ee837d7d5c6f572712028d276c0fdf888d")
    recipe=patches.replace(recipe,'        "main/main.c": "main",','''        "main/main.c": "main",
        "components/loom_system_assets/loom_system_assets.c": "loom_system_assets",''')
    recipe=patches.replace(recipe,"        if font:\n", """        if name == "main/main.c":
            flags.extend(PAIR_CFLAGS)
        if font:
""")
    db="build/compile_commands.json"
    entries=json.loads(stock.pinned(base/db,stock.SOURCES[db]))
    includes=set()
    for suffix in ("/nvs_api.cpp","/esp_crt_bundle.c"):
        rs=[row for row in entries if row["file"].endswith(suffix)]
        need(len(rs)==1,"missing pinned include flags")
        flags=shlex.split(rs[0]["command"])
        includes.update(x for x in flags if x.startswith("-I"))
        if suffix.endswith("esp_crt_bundle.c"):
            includes.update(x for x in flags if x.startswith("-D") and ("PSA" in x or "MBEDTLS" in x))
    helper=work/"link_helper.py"
    helper.write_bytes(recipe)
    sys.modules["overlay"]=overlay.load("paired_install_504",old/"overlay.py")
    try: linker=overlay.load("paired_install_link",helper)
    finally: sys.modules["overlay"]=overlay
    need(linker.BASE==base,"cached link recipe drift")
    linker.PAIR_CFLAGS=sorted(includes)
    linker.link(work,stock,files)


def body_562(path, static):
    raw=pin(b562.ROOT/path,static[path]["sha256"])
    if path=="main.lua": raw=b562.changes.main_lua(raw)
    if path=="ui/launcher.lua": raw=b562.fix.launcher(b562.changes.launcher_lua(raw))
    if path=="api/ui.lua": raw=b562.fix.kit(raw)
    return raw


def build(out):
    b,pack,static=b562.native_base()
    overlay,sdk,script=b["overlay"],b["SDK"],b["RECIPE"]
    need(Path(sys.executable)==sdk and not sys.flags.optimize,"pinned IDF Python required")
    pin(script,"b413157de169365e9e42626249fb78a494e22072cde9e94b2d4663563342373b")
    recipe_mod=overlay.load("recipe565",script)
    recipe_mod.checked(recipe_mod.PINS)
    recipe,layout,_=recipe_mod.load_recipe()
    old=json.loads(pin(ARCH/"RESULT.json",RECEIPT))
    prev_assets=json.loads(pin(ARCH/"SYSTEM-ASSETS.json",ASSETS_PIN))["files"]
    need(old["candidate"]=="562" and old["vibe_baseline"]==layout and
         (recipe.MAIN,recipe.LIMIT)==(0x210000,2031616),"layout mismatch")
    prior_image=pin(ARCH/"loom-idea-562-main-app.bin",IMAGE_PIN)
    recipe.toolchain_checks()
    cfg=(recipe_mod.BUILD/"config/sdkconfig.h").read_text()
    for option in ("CONFIG_MBEDTLS_ECP_DP_SECP256R1_ENABLED 1","CONFIG_MBEDTLS_ECDSA_C 1",
                   "CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE 1","CONFIG_ESP_IRIS_MAX_RPC_HANDLERS 8"):
        need(f"#define {option}\n" in cfg,"SDK configuration drift: "+option)
    need("#define CONFIG_ESP_MOSAICO_APP_AUTO_ACCEPT " not in cfg,"automatic accept drift")
    base,stock,native_556=overlay.patches()
    parent=json.loads(pin(b562.PRIOR/"RESULT.json",b562.RESULT_SHA))
    need({k:sha(v) for k,v in native_556.items()}==parent["generated_sha256"],"556 native drift")
    native_562=b562.changes.native(native_556)
    native_565=patches.native(native_562)
    changed=sorted(k for k in native_565 if native_565[k]!=native_562.get(k))
    need(changed==sorted([patches.H,patches.C,patches.BIND,patches.MAIN,patches.TRUST]),"native scope")
    with TemporaryDirectory(prefix="loom-565-paired-") as temp:
        work=Path(temp).resolve()
        source=work/"assets"
        source.mkdir()
        rows={}
        assets={}
        for name in static:
            raw=body_562(name,static)
            need(raw in prior_image and prev_assets[name]==dict(bytes=len(raw),sha256=sha(raw)),
                 "cannot reproduce 562 SYSTEM path: "+name)
            patch={"ui/launcher.lua":patches.launcher,"main.lua":patches.entry,
                   "core/ui_runtime.lua":patches.runtime}.get(name)
            if patch: raw=patch(raw)
            target=source/name
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(raw)
            rows[name]=dict(bytes=len(raw),sha256=sha(raw))
            assets[name]=raw
        need(len(rows)==74 and {k for k in rows if rows[k]!=prev_assets[k]}=={"ui/launcher.lua","main.lua","core/ui_runtime.lua"},"SYSTEM scope")
        pack.PINS=tuple((name,meta["bytes"],meta["sha256"]) for name,meta in rows.items())
        link_app(base,stock,native_565.copy(),work,source,overlay,pack)
        elf=work/"s31"/(recipe.NAME+".elf")
        target=work/IMAGE
        tool=[str(sdk),"-I","-B","-m","esptool","--chip","esp32s31"]
        subprocess.run([*tool,"elf2image",*recipe.FLAGS,"-o",target,elf],timeout=20,check=True,cwd=work)
        info=subprocess.check_output([*tool,"image-info",target],timeout=10)
        raw=target.read_bytes()
        app=recipe_mod.image_info(recipe,target,elf,sha(elf.read_bytes()))
        from elftools.elf.elffile import ELFFile
        with elf.open("rb") as f:
            symbols={s.name for s in ELFFile(f).get_section_by_name(".symtab").iter_symbols()
                     if s["st_shndx"]!="SHN_UNDEF"}
        need({"l565_pair_accept","l565_revoke","psa_verify_message","psa_mac_compute","rpc","loom_launcher_psram"}
             <= symbols,"native key path or resident owner missing")
        need(b"(valid)" in info and b"loom-pkgs" in raw and b"Loom USB Install v1" in raw and
             b"Allow USB Install (45s)" not in raw and app["partition"]=="main_app" and
             app["offset"]==recipe.MAIN and len(raw)<recipe.LIMIT,"unexpected image")
        for name,val in assets.items():
            need(val in raw and bytes.fromhex(rows[name]["sha256"]) in raw,"missing SYSTEM: "+name)
        pin(ARCH/"loom-idea-562-main-app.bin",IMAGE_PIN)
        result=dict(candidate="565",sealed_562_unchanged=True,app=app,vibe_baseline=layout,
            intended_partition="main_app",other_partition_artifacts=False,verified_embedded_assets=len(rows),
            modified_lua=["core/ui_runtime.lua","main.lua","ui/launcher.lua"],modified_native=changed,paired_key_capacity=1,device_requests=0,
            installed=False,deployment_ready=False)
        out.mkdir(mode=0o700)
        for name,data in ((IMAGE,raw),("image-info.txt",info),("RESULT.json",(json.dumps(result,indent=2)+"\n").encode()),
                          ("SYSTEM-ASSETS.json",pack.manifest_bytes(pack.describe(rows)))):
            (out/name).write_bytes(data)
        print(json.dumps(result,indent=2),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    if args.output.exists() or args.output.is_symlink(): parser.error("new output directory required")
    build(args.output.absolute())
