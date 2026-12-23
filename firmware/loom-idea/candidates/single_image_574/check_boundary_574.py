"""Examine reversible candidate's exact linked code boundaries; no device I/O."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re
import shlex
from subprocess import check_output

from elftools.elf.elffile import ELFFile

CAND=Path(__file__).resolve().parent
DEP=CAND.parents[1]/".deps/display-build-496-stable-display"

def accept(elf,validated_image,out):
    report=json.loads(validated_image.read_bytes())
    assert report["elf_sha256"]==sha256(elf.read_bytes()).hexdigest()
    assert report["image_checksum_valid"] and report["system_assets_verified"]==74
    assert report["space_left_bytes"]>0 and report["installed"] is False
    assert report["persistent_device_model_writes"] is False
    with elf.open("rb") as fin:
        e=ELFFile(fin)
        sym=e.get_section_by_name(".symtab")
        names={x.name for x in sym.iter_symbols() if x["st_shndx"]!="SHN_UNDEF"}
        ready={
            "loom_stationary_press_569","loom_571_asset_bytes","loom_system_read","l565_init",
            "l565_pair_accept","l565_revoke","esp_iris_file_volume_register_deferred",
            "esp_ota_mark_app_valid_cancel_rollback","loom_launcher_accept_once",
            "loom_config_static_sta_ready","loom_config_static_sta_lost",
        }
        assert ready<=names, sorted(ready-names)
        sections={sec:e.get_section_by_name(sec).data() for sec in (".flash.text",".flash.rodata",".iram0.text")}
        assert b"/nand/loom-os/system-bundles/" not in sections[".flash.rodata"]
        assert all(x in sections[".flash.rodata"] for x in (b"loom-pkgs\0",b"/nand/loom-os/state/loom-usb-install-v1"))
        assert "loom_system_prepare" not in names
    db=json.loads((DEP/"build/compile_commands.json").read_bytes())
    command,=(r["command"] for r in db if r["file"]==str(DEP/"main/main.c"))
    compiler=Path(shlex.split(command)[0])
    dis=compiler.with_name("riscv32-esp-elf-objdump")
    def asm(name):
        val=check_output([dis,"--disassemble="+name,elf],text=True,timeout=10)
        assert f"<{name}>:" in val
        return val
    cache=asm("loom_571_asset_bytes")
    assert not re.search(r"<(?:open|fopen|read|lfs_file_open|esp_vfs)[^>]*>",cache)
    assert "<loom_571_inflate>" in cache and "<loom_system_sha256>" in cache
    assert "<tinfl_decompress>" in asm("loom_571_inflate")
    boot=asm("app_main")
    assert "<l565_init>" in boot and not re.search(r"<(?:esp_wifi_.*|httpd_start|loom_config_static_sta_ready)>",boot)
    for caller,callee in (
        ("esp_iris_mark_healthy","__wrap_esp_iris_platform_mark_healthy"),
        ("__wrap_esp_iris_platform_mark_healthy","esp_iris_platform_mark_healthy"),
        ("esp_iris_platform_mark_healthy","__wrap_esp_ota_mark_app_valid_cancel_rollback"),
        ("__wrap_esp_ota_mark_app_valid_cancel_rollback","esp_ota_mark_app_valid_cancel_rollback"),
    ):
        assert f"<{callee}>" in asm(caller)
    data=dict(s31_compiled_protected_symbols=sorted(ready), nand_system_dependency=False,
              fixed_embedded_asset_sha_and_bounds=True, boot_starts_wifi_or_web=False,
              ota_call_graph_unchanged=True, storage_scope_changed=False,
              checksums_and_offsets=report, device_io=0)
    with out.open("x") as fd:
        json.dump(data,fd,indent=2); fd.write("\n")

if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("elf",type=Path)
    p.add_argument("validated_image",type=Path)
    p.add_argument("new_report",type=Path)
    a=p.parse_args()
    accept(a.elf,a.validated_image,a.new_report)
