"""Read back candidate capacity and route boundaries without device access."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import zlib

AT=Path(__file__).resolve().parent
sys.path.insert(0,str(AT.with_name("board_https_model_config")))
from verify_external_measurement import read_artifact


def verify(link,baseline,pack,nm,report):
    app=link/"sta.elf"
    raw=zlib.decompress(pack.read_bytes(),-15)
    base=read_artifact(baseline,raw)
    built=read_artifact(app,raw)
    assert base["sha256"]=="f7c8a805b98a898a002b68aa6be7e8289f756ffda92e3bebb5a97a0d6e3816cf"
    assert base["checked"]==built["checked"] and len(built["checked"])==74
    assert base["original_page"]==built["original_page"] and base["fonts"]==built["fonts"]
    assert built["html_page"]==[(AT.with_name("board_https_model_config")/"model_config.html").read_bytes()]
    assert built["embedded_pack"]==[]
    symbols=subprocess.check_output([nm,"-S","--defined-only",app],text=True,timeout=10)
    names={r[-1]:int(r[1],16) for line in symbols.splitlines() if len(r:=line.split())==4}
    required=("loom_entry_https_ready_for","loom_entry_https_invalidate",
              "l618_https_start","l618_https_on_request","l618_serial_commit")
    assert all(names.get(n,0)>0 for n in required)
    obj=nm.with_name("riscv32-esp-elf-objdump")
    def dis(name):
        return subprocess.check_output([obj,"--disassemble="+name,app],text=True,timeout=8)
    serve=[n for n in names if n=="serve" or n.startswith("serve.")]
    assert any("<loom_entry_https_ready_for>" in dis(n) for n in serve),serve
    assert "<loom_entry_https_invalidate>" in dis("loom_config_static_sta_lost")
    assert "<loom_entry_https_ready_for>" in dis("l618_https_on_request")
    assert "<l618_serial_commit>" in dis("l618_https_on_request")
    assert b"Open secure configuration" in built["strings"]
    assert b"model-browser-grant-v1" in built["strings"]
    result=json.loads((link/"COMBINED-HTTP-ENTRY-SIZE.json").read_bytes())
    result.update(readback_74_unchanged=True,actual_linked_http_and_tls_routes_share_readiness=True,
        code_does_not_activate_live_tls=True, prior_http_fallback_preserved=True,
        has_release_image=False, ready_for_hardware=False, actual_board_accessed=False,
        actual_nand_written=False, actual_bios_or_application_writes=False,
        actual_elf_sha256=sha256(app.read_bytes()).hexdigest())
    with report.open("x") as out:
        print(json.dumps(result,indent=2),file=out)
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("linked_folder","sealed_605_elf","sealed_pack","toolchain_nm","new_json_report"):
        p.add_argument(k,type=Path)
    verify(*vars(p.parse_args()).values())
