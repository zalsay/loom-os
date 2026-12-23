"""Build app-only 566 with a storage-free pairing boot path; keep 565/562 immutable."""
import argparse
from importlib.util import spec_from_file_location,module_from_spec
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory

import storage_patch as fix
CAND=Path(__file__).resolve().parent
PREV=CAND.with_name("paired_install_565")
sys.path.insert(0,str(PREV))
spec=spec_from_file_location("candidate_565_pinned",PREV/"build.py")
b565=module_from_spec(spec)
spec.loader.exec_module(b565)
sys.path.remove(str(PREV))
b562=b565.b562
pin,sha,need=b565.pin,b565.sha,b565.need
ARCH=b562.ARCHIVE/"2026-12-18-ep04-idea-565-paired-install-candidate"
BINARY="loom-idea-566-main-app.bin"
P565="067d246ae7f09a1a1459ab73bc0b036f77a9142f2f3be3d853a4e101a83c3b06"
MANIFEST="cd94b445f7b1a84afe2dbaab489483fc3106e921749330bed9ca8f8746350b32"
STATIC_PINS={
    PREV/"build.py":"9cab6fbd86e35c4cad66fb870dd08e21e3f1cd3e555a5694db0effb718dd14b7",
    PREV/"patches.py":"aed3c37c1acba2cf6028837001ee0ca4806a314823e0e40b9e2a269fd3efb911",
    PREV/"loom_install_trust.inc":"354b4204513f6a90fc924a3240a0a719a043c747c1e043cc0e8066aa87d6afd0",
    ARCH/"RESULT.json":"b5fc645b03978a27729931fc53a899e84d54b1a8b16bba7f2bc0353bf1bfc2db",
    ARCH/"SYSTEM-ASSETS.json":MANIFEST,
    ARCH/"loom-idea-565-main-app.bin":P565,
}


def boot_review(base, elf, symbols):
    db=json.loads((base/"build/compile_commands.json").read_bytes())
    row,=(i for i in db if i["file"]==str(base/"main/main.c"))
    gcc=Path(shlex.split(row["command"])[0])
    objdump=gcc.with_name("riscv32-esp-elf-objdump")
    def function(name):
        return subprocess.check_output([objdump,"--disassemble="+name,elf],text=True,timeout=8)
    boot=function("l565_init")
    boot_targets={x for x in re.findall(r'<([^>]+)>',boot) if not x.startswith("l565")}
    entropy={"bootloader_random_enable","esp_fill_random","bootloader_random_disable"}
    allowed=entropy|{"memcmp","memset","__stack_chk_fail","__stack_chk_guard"}
    need("<l565_init>" in function("app_main") and entropy<=boot_targets<=allowed,
         "566 early pairing boot contains an unexpected dependency: "+str(boot_targets))
    need("nvs_flash_init" not in symbols and "nvs_set_blob" not in function("l566_prepare")
         and {"l566_prepare","l565_pair_accept","l565_revoke","psa_verify_message"}<=symbols,
         "default NVS init remains or paired control is missing")
    return sorted(boot_targets)


def build(out):
    for path,digest in STATIC_PINS.items(): pin(path,digest)
    pin(b565.ARCH/"loom-idea-562-main-app.bin",b565.IMAGE_PIN)
    old=json.loads((ARCH/"RESULT.json").read_bytes())
    old_raw=(ARCH/"loom-idea-565-main-app.bin").read_bytes()
    manifest=(ARCH/"SYSTEM-ASSETS.json").read_bytes()
    rows=json.loads(manifest)["files"]
    b,pack,static=b562.native_base()
    overlay,sdk,script=b["overlay"],b["SDK"],b["RECIPE"]
    need(Path(sys.executable)==sdk and not sys.flags.optimize,"pinned IDF Python required")
    pin(script,"b413157de169365e9e42626249fb78a494e22072cde9e94b2d4663563342373b")
    rec=overlay.load("recipe566",script)
    rec.checked(rec.PINS)
    recipe,layout,_=rec.load_recipe()
    need(old["candidate"]=="565" and old["vibe_baseline"]==layout and
         (recipe.MAIN,recipe.LIMIT)==(0x210000,2031616),"layout changed")
    recipe.toolchain_checks()
    base,stock,native_556=overlay.patches()
    prior_556=json.loads(pin(b562.PRIOR/"RESULT.json",b562.RESULT_SHA))
    need({k:sha(v) for k,v in native_556.items()}==prior_556["generated_sha256"],"556 baseline changed")
    exact_565=b565.patches.native(b562.changes.native(native_556))
    revised=fix.native(exact_565)
    changed=sorted(k for k in revised if revised[k]!=exact_565.get(k))
    need(changed==sorted((fix.TRUST,fix.STORE)),"storage change scope drift")
    assets={}
    with TemporaryDirectory(prefix="loom-566-readonly-") as tmp:
        work=Path(tmp).resolve()
        source=work/"assets"
        for name in rows:
            raw=b565.body_562(name,static)
            patch={"ui/launcher.lua":b565.patches.launcher,"main.lua":b565.patches.entry,
                   "core/ui_runtime.lua":b565.patches.runtime}.get(name)
            if patch: raw=patch(raw)
            need(raw in old_raw and dict(bytes=len(raw),sha256=sha(raw))==rows[name],
                 "565 visual/Lua baseline changed: "+name)
            target=source/name
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(raw)
            assets[name]=raw
        pack.PINS=tuple((name,row["bytes"],row["sha256"]) for name,row in rows.items())
        b565.link_app(base,stock,revised.copy(),work,source,overlay,pack)
        elf=work/"s31"/(recipe.NAME+".elf")
        from elftools.elf.elffile import ELFFile
        with elf.open("rb") as f:
            symbols={s.name for s in ELFFile(f).get_section_by_name(".symtab").iter_symbols()
                     if s["st_shndx"]!="SHN_UNDEF"}
        boot_calls=boot_review(base,elf,symbols)
        print("PASS pairing boot call targets (entropy/RAM only):",boot_calls,flush=True)
        image=work/BINARY
        tool=[str(sdk),"-I","-B","-m","esptool","--chip","esp32s31"]
        subprocess.run([*tool,"elf2image",*recipe.FLAGS,"-o",image,elf],timeout=20,check=True,cwd=work)
        info=subprocess.check_output([*tool,"image-info",image],timeout=10)
        raw=image.read_bytes()
        app=rec.image_info(recipe,image,elf,sha(elf.read_bytes()))
        need(b"(valid)" in info and b"/nand/loom-os/state/loom-usb-install-v1" in raw
             and b"install_key1\0" not in raw and b"loom-pkgs" in raw and
             app["partition"]=="main_app" and app["offset"]==recipe.MAIN and len(raw)<recipe.LIMIT,
             "unexpected app image")
        for name,val in assets.items():
            need(val in raw and bytes.fromhex(rows[name]["sha256"]) in raw,"missing SYSTEM: "+name)
        pin(ARCH/"loom-idea-565-main-app.bin",P565)
        pin(b565.ARCH/"loom-idea-562-main-app.bin",b565.IMAGE_PIN)
        result=dict(candidate="566",sealed_565_unchanged=True,sealed_562_unchanged=True,
            app=app,vibe_baseline=layout,intended_partition="main_app",other_partition_artifacts=False,
            verified_embedded_assets=len(rows),modified_lua=[],modified_native=changed,
            pairing_boot_calls=boot_calls,pairing_boot_persistent_io=0,pairing_uses_nvs=False,
            pairing_auth_record="one lazy-read private record; create or remove only after confirmed owner action",
            device_requests=0,installed=False,deployment_ready=False)
        out.mkdir(mode=0o700)
        for name,data in ((BINARY,raw),("image-info.txt",info),("SYSTEM-ASSETS.json",manifest),
                          ("RESULT.json",(json.dumps(result,indent=2)+"\n").encode())):
            (out/name).write_bytes(data)
        print(json.dumps(result,indent=2),flush=True)
if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("output",type=Path)
    a=parser.parse_args()
    if a.output.exists() or a.output.is_symlink(): parser.error("new output folder required")
    build(a.output.absolute())
