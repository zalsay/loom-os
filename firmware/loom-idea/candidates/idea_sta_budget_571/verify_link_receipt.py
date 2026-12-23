"""Verify actual S31 diagnostic ELF, byte readback and image capacity without a device."""
import argparse
import ctypes
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import shlex
import subprocess
from tempfile import TemporaryDirectory
import zlib

import budget_detail as detail
import compact_route
import font_assets


def verify(elf, out):
    from elftools.elf.elffile import ELFFile
    from esptool.bin_image import LoadFirmwareImage
    origin = detail.load_probe()
    state, _, _ = origin.old.b562.native_base()
    sdk, script, overlay = state["SDK"], state["RECIPE"], state["overlay"]
    recipe_module = overlay.load("recipe571_readback_only", script)
    recipe_module.checked(recipe_module.PINS)
    recipe, _, _ = recipe_module.load_recipe()
    base, _, _ = overlay.patches()

    with elf.open("rb") as fp:
        obj = ELFFile(fp)
        assert obj.elfclass == 32 and obj.header["e_machine"] == "EM_RISCV"
        symtab = obj.get_section_by_name(".symtab")
        names = set(s.name for s in symtab.iter_symbols() if s["st_shndx"] != "SHN_UNDEF")
        assert {"loom_config_static_sta_ready", "loom_config_static_sta_lost", "esp_wifi_init",
                "httpd_start", "tinfl_decompress"} <= names
        def objects(name):
            values = []
            for sym in symtab.get_symbol_by_name(name) or []:
                assert sym["st_info"]["type"] == "STT_OBJECT" and sym["st_size"] > 0
                section = obj.get_section(sym["st_shndx"])
                off = sym["st_value"]-section["sh_addr"]
                assert section.name == ".flash.rodata" and off >= 0
                data=section.data()[off:off+sym["st_size"]]
                values.append(data)
            return values
        public, = objects("loom_public_config_page")
        assert sha256(gzip.decompress(public)).hexdigest() == compact_route.PIN
        system, = objects("loom_system_deflate")
        whole = zlib.decompress(system, wbits=-15)
        manifest_fingerprints, = objects("loom_system_whole_sha")
        assert sha256(whole).digest() == manifest_fingerprints
        observed_fonts = sorted((len(raw), sha256(raw).hexdigest())
                                for raw in (zlib.decompress(font, wbits=-15)
                                            for font in objects("loom_571_font_deflate")))
        expected = []
        font_pairs = []
        for pt in (14,36):
            src = base / font_assets.FONT / f"lv_font_montserrat_{pt}.c"
            _, raw, original_pack = font_assets.compress(src.read_bytes(), pt)
            expected.append((len(raw), sha256(raw).hexdigest()))
            font_pairs.append(raw)
        assert observed_fonts == sorted(expected)

    db=json.loads((base/"build/compile_commands.json").read_bytes())
    row,=(entry for entry in db if entry["file"]==str(base/"main/main.c"))
    gcc=Path(shlex.split(row["command"])[0])
    objdump=gcc.with_name("riscv32-esp-elf-objdump")
    start = subprocess.check_output([objdump, "--disassemble=app_main", elf], text=True, timeout=12)
    calls = re.findall(r'\b(?:jal|j)\s+[^\n]*?<([^>]+)>', start)
    assert "<l565_init>" in start and not re.search(r"loom_config_static|httpd_start|esp_wifi_(?:init|start|connect)",start)
    pairing = subprocess.check_output([objdump,"--disassemble=l565_init",elf],text=True,timeout=12)
    for expected_call in ("bootloader_random_enable","bootloader_random_disable","esp_fill_random"):
        assert "<"+expected_call+">" in pairing
    with TemporaryDirectory(prefix="loom571-readback-") as tmp:
        work=Path(tmp)
        source=work/"assets"
        _, _, _, assets=origin.t.baseline_568(source)
        assets["api/ui.lua"]=origin.old.change.ui_kit(assets["api/ui.lua"])
        assert whole == b"".join(assets.values())
        binary=work/"transient.bin"
        tool=[str(sdk),"-I","-B","-m","esptool","--chip","esp32s31"]
        subprocess.run([*tool,"elf2image",*recipe.FLAGS,"-o",binary,elf],timeout=20,check=True,cwd=work)
        image_data=binary.read_bytes()
        obj=LoadFirmwareImage("esp32s31",image_data)
        assert obj.chip_id==32 and obj.append_digest and obj.calculate_checksum()==obj.checksum
        assert obj.stored_digest==obj.calc_digest and obj.data_length+32==len(image_data)
        assert public in image_data and system in image_data
        remaining=recipe.LIMIT-len(image_data)
        report=dict(scope="offline retained-slot readback only: no runnable provisioning flow or saved model config",
                    image_bytes=len(image_data), main_app_capacity_bytes=recipe.LIMIT,
                    image_sha256=sha256(image_data).hexdigest(), elf_sha256=sha256(elf.read_bytes()).hexdigest(),
                    space_left_bytes=remaining, image_checksum_valid=True, app_flash_offset=hex(recipe.MAIN),
                    embedded_static_resource_gzip_bytes=len(public), original_public_resource_exact=True,
                    system_assets_verified=len(assets), compressed_system_bytes=len(system),
                    published_psram_system_and_fonts_bytes=len(whole)+sum(len(v) for v in font_pairs),
                    bootstrap_application_starts_wifi_or_http=False, startup_pairing_rng_targets_retained=True,
                    board_wifi_provisioning_exists=False, persistent_device_model_writes=False,
                    board_requests=0, installed=False, production_ready=False)
    if out.exists():
        raise FileExistsError(out)
    out.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("diagnostic_elf",type=Path)
    p.add_argument("new_report",type=Path)
    a=p.parse_args()
    verify(a.diagnostic_elf.absolute(), a.new_report)
