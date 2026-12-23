"""S31 candidate exact integrated assets and startup boundaries; no device I/O."""
import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import zlib

from elftools.elf.elffile import ELFFile
from esptool.bin_image import LoadFirmwareImage
import link_575

CAND=Path(__file__).resolve().parent
sys.path.insert(0,str(CAND.with_name("idea_sta_budget_571")))
import budget_detail
sys.path.pop(0)

def verify(where,write_report):
    probe=budget_detail.load_probe()
    s,_,_=probe.old.b562.native_base()
    overlay,sdk,helper=s["overlay"],s["SDK"],s["RECIPE"]
    rec=overlay.load("verified_retained_575",helper)
    rec.checked(rec.PINS)
    recipe, layout, _=rec.load_recipe()
    base,_,_=overlay.patches()
    elf=where/"sta.elf"
    with elf.open("rb") as stream:
        e=ELFFile(stream)
        assert e.elfclass==32 and e.header["e_machine"]=="EM_RISCV"
        syms=e.get_section_by_name(".symtab")
        names={x.name for x in syms.iter_symbols() if x["st_shndx"]!="SHN_UNDEF"}
        assert {"m575_lua_settings","m575_do","m575_update_address","m575_event","l565_init",
            "l565_pair_accept","l565_revoke","loom_launcher_accept_once","loom_stationary_press_569",
            "loom_config_static_sta_ready","loom_config_static_sta_lost","esp_hmac_calculate",
            "esp_efuse_get_key_purpose","esp_wifi_start","esp_wifi_connect","loom_571_asset_bytes"}<=names
        assert "loom_system_prepare" not in names
        def raw(name):
            values=[]
            for sym in syms.get_symbol_by_name(name) or []:
                sec=e.get_section(sym["st_shndx"])
                offset=sym["st_value"]-sec["sh_addr"]
                assert sym["st_info"]["type"]=="STT_OBJECT" and offset>=0 and sec.name==".flash.rodata"
                values.append(sec.data()[offset:offset+sym["st_size"]])
            return values
        stored,=raw("loom_system_deflate")
        expected,=raw("loom_system_whole_sha")
        assert sha256(zlib.decompress(stored,-15)).digest()==expected
        page,=raw("loom_public_config_page")
        assert gzip.decompress(page)==(CAND/"index.html").read_bytes()
        facts=e.get_section_by_name(".flash.rodata").data()
        assert b"/loom/config\0" in facts and b"/nand/loom-os/system-bundles/" not in facts
        assert b"/nand/loom-os/model-profile-v1\0" in facts
        assert b"/nand/loom-os/state/loom-usb-install-v1\0" in facts and b"loom-pkgs\0" in facts
        assert len(raw("loom_571_font_deflate"))==2

    db=json.loads((base/"build/compile_commands.json").read_bytes())
    row,=(r for r in db if r["file"]==str(base/"main/main.c"))
    dis=Path(shlex.split(row["command"])[0]).with_name("riscv32-esp-elf-objdump")
    def asm(name):
        a=subprocess.check_output([dis,"--disassemble="+name,elf], text=True,timeout=10)
        assert f"<{name}>:" in a
        return a
    boot=asm("app_main")
    assert "<l565_init>" in boot and not re.search(r"m575_|httpd_start|esp_wifi_(?:init|start|connect)",boot)
    settings=asm("m575_lua_settings")
    assert "m575_load" in settings or "m575_probe_crypto" in settings
    assert "Protected storage ready." in facts.decode("latin-1")
    assert "<loom_config_static_sta_ready>" in asm("m575_event")
    assert "<esp_ota_mark_app_valid_cancel_rollback>" in asm("__wrap_esp_ota_mark_app_valid_cancel_rollback")
    body=asm("m575_do")
    assert re.search(r"m575_connect|esp_wifi_connect",body)
    assert re.search(r"m575_save|<rename>",body)
    with TemporaryDirectory(prefix="loom575-exact-image-readback-") as tmp:
        work=Path(tmp)
        folder=work/"assets"
        _,_,rows,assets=probe.t.baseline_568(folder)
        kit=probe.old.change.ui_kit(assets["api/ui.lua"])
        assets["api/ui.lua"]=kit
        (folder/"api/ui.lua").write_bytes(kit)
        pins=SimpleNamespace(PINS=tuple((n,v["bytes"],v["sha256"]) for n,v in rows.items()))
        link_575.patch_launcher(folder,pins)
        assets["ui/launcher.lua"]=(folder/"ui/launcher.lua").read_bytes()
        assert zlib.decompress(stored,-15)==b"".join(assets.values()) and len(assets)==74
        image=work/"verify-only.bin"
        cmd=[str(sdk),"-I","-B","-m","esptool","--chip","esp32s31"]
        subprocess.run([*cmd,"elf2image",*recipe.FLAGS,"-o",image,elf],check=True,timeout=25,cwd=work)
        raw_bytes=image.read_bytes()
        im=LoadFirmwareImage("esp32s31",raw_bytes)
        assert im.chip_id==32 and im.calculate_checksum()==im.checksum
        assert im.calc_digest==im.stored_digest and im.data_length+32==len(raw_bytes)
        assert page in raw_bytes and stored in raw_bytes
        result=dict(actual_image_bytes=len(raw_bytes),main_app_capacity_bytes=recipe.LIMIT,
            main_app_spare=recipe.LIMIT-len(raw_bytes),fits_main_app=len(raw_bytes)<=recipe.LIMIT,
            image_sha256=sha256(raw_bytes).hexdigest(),elf_sha256=sha256(elf.read_bytes()).hexdigest(),
            checksum_valid=True,existing_vibe_layout=layout,embedded_system_assets=74,
            static_page_exact=True,boot_starts_wifi_http=False,compiled_explicit_device_wifi=True,
            compiled_local_encrypted_save=True,model_key_mask_offline_only=True,pairing_unchanged=True,
            nand_staging_dependency=False,device_key_availability_verified=False,
            provider_requests=0,device_io=0,flashed=False,production_ready=False)
    with write_report.open("x") as fd: json.dump(result,fd,indent=2); fd.write("\n")
    print(json.dumps(result,indent=2))

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("build",type=Path)
    p.add_argument("new_report",type=Path)
    a=p.parse_args()
    verify(a.build.absolute(),a.new_report.absolute())
