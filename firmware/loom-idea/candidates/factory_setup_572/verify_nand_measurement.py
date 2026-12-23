"""Read back the S31 diagnostic image and prove NAND binding before first frame."""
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

CAND=Path(__file__).resolve().parent
sys.path.insert(0,str(CAND.with_name("idea_sta_budget_571")))
import budget_detail
import compact_route
sys.path.pop(0)


def verify(where, report):
    from elftools.elf.elffile import ELFFile
    from esptool.bin_image import LoadFirmwareImage
    probe=budget_detail.load_probe()
    build, _, _=probe.old.b562.native_base()
    overlay,sdk,script=build["overlay"],build["SDK"],build["RECIPE"]
    rec=overlay.load("recipe572_verified",script)
    rec.checked(rec.PINS)
    recipe,layout,_=rec.load_recipe()
    base,_,_=overlay.patches()
    elf=where/"sta.elf"
    nand=where/"external-system"
    asset_metadata=json.loads((nand/"BUNDLE.json").read_text())
    asset=(nand/asset_metadata["file"]).read_bytes()
    assert sha256(asset).hexdigest()==asset_metadata["sha256"] and len(asset)==asset_metadata["bytes"]
    with elf.open("rb") as fp:
        ef=ELFFile(fp)
        assert ef.header["e_machine"]=="EM_RISCV" and ef.elfclass==32
        table=ef.get_section_by_name(".symtab")
        names={s.name for s in table.iter_symbols() if s["st_shndx"]!="SHN_UNDEF"}
        assert {"loom_system_prepare","loom_config_static_sta_ready","loom_config_static_sta_lost","l565_init",
                "esp_wifi_init","httpd_start","loom_launcher_accept_once"}<=names
        def section_const(name):
            sym,=table.get_symbol_by_name(name)
            section=ef.get_section(sym["st_shndx"])
            addr=sym["st_value"]-section["sh_addr"]
            assert addr>=0 and section.name==".flash.rodata" and sym["st_size"]>0
            return section.data()[addr:addr+sym["st_size"]]
        assert section_const("loom_system_nand_sha256").hex()==asset_metadata["sha256"]
        p=section_const("loom_public_config_page")
        assert sha256(gzip.decompress(p)).hexdigest()==compact_route.PIN
        platforms=[name for name in names if name.startswith("start_board_display")]
        assert platforms
    db=json.loads((base/"build/compile_commands.json").read_text())
    row,=(x for x in db if x["file"]==str(base/"main/main.c"))
    compiler=Path(shlex.split(row["command"])[0])
    objdump=compiler.with_name("riscv32-esp-elf-objdump")
    platform="".join(subprocess.check_output([objdump,"--disassemble="+name,elf],text=True,timeout=12)
                     for name in sorted(platforms))
    assert (platform.index("<loom_storage_init>") < platform.index("<loom_system_prepare>")
            < platform.index("<loom_system_vfs_init>"))
    assert "<loom_launcher_accept_once>" not in platform
    main=subprocess.check_output([objdump,"--disassemble=app_main",elf],text=True,timeout=12)
    assert not re.search(r"loom_config_static_sta_|httpd_start|esp_wifi_(?:init|start|connect)",main)
    with TemporaryDirectory(prefix="loom572-verify-") as tmp:
        folder=Path(tmp)
        source=folder/"assets"
        _,_,_,system=probe.t.baseline_568(source)
        system["api/ui.lua"]=probe.old.change.ui_kit(system["api/ui.lua"])
        assert asset==b"".join(system.values()) and len(system)==74
        image=folder/"measurement-only.bin"
        tool=[str(sdk),"-I","-B","-m","esptool","--chip","esp32s31"]
        subprocess.run([*tool,"elf2image",*recipe.FLAGS,"-o",image,elf],check=True,timeout=25,cwd=folder)
        raw=image.read_bytes()
        obj=LoadFirmwareImage("esp32s31",raw)
        assert obj.chip_id==32 and obj.calculate_checksum()==obj.checksum and obj.calc_digest==obj.stored_digest
        assert obj.data_length+32==len(raw) and p in raw and asset not in raw and asset_metadata["intended_read_only_nand_path"].encode() in raw
        report_data=dict(scope="offline linked NAND/STA and static preview path; no runnable Wi-Fi/model setup",
            main_app_bytes=len(raw), capacity_bytes=recipe.LIMIT, spare_bytes=recipe.LIMIT-len(raw),
            image_sha256=sha256(raw).hexdigest(), verify_app_image=True, retained_vibe_layout=layout,
            system_bytes_verified=len(asset), verified_system_assets=len(system), system_sha256=asset_metadata["sha256"],
            exact_bundle_metadata_in_flash=True, gate_before_SYSTEM_mount=True, pairing_code_retained=True,
            boot_starts_wifi_or_http=False, real_model_write_route=False, device_requests=0, installed=False,
            real_ota_fallback_verified=False, production_ready=False)
    with report.open("x") as fp:
        json.dump(report_data,fp,indent=2)
        fp.write("\n")
    print(json.dumps(report_data,indent=2),flush=True)


if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("link_output",type=Path)
    a.add_argument("new_report",type=Path)
    p=a.parse_args()
    verify(p.link_output.absolute(),p.new_report.absolute())
