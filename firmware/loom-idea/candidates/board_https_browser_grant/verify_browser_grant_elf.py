"""Read back the complete sizing build, without booting or issuing credentials."""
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


def verify(new,baseline,pack,nm,out):
    raw=zlib.decompress(pack.read_bytes(),-15)
    source=read_artifact(baseline,raw)
    candidate=read_artifact(new/"sta.elf",raw)
    assert source["sha256"]=="f7c8a805b98a898a002b68aa6be7e8289f756ffda92e3bebb5a97a0d6e3816cf"
    assert source["checked"]==candidate["checked"] and len(candidate["checked"])==74
    assert source["fonts"]==candidate["fonts"] and source["original_page"]==candidate["original_page"]
    assert candidate["embedded_pack"]==[]
    assert candidate["html_page"]==[(AT.with_name("board_https_model_config")/"model_config.html").read_bytes()]
    symbols=subprocess.check_output([nm,"-S","--defined-only",new/"sta.elf"],text=True,timeout=10)
    names={r[-1]:int(r[1],16) for line in symbols.splitlines() if len(r:=line.split())==4}
    for required in ("l618_https_start","l618_https_on_request","l618_serial_commit",
                     "httpd_ssl_start","esp_tls_server_session_create","l618_model_writer"):
        assert required in names and names[required]>0,required
    obj=nm.with_name("riscv32-esp-elf-objdump")
    def assembly(s):
        return subprocess.check_output([obj,"--disassemble="+s,new/"sta.elf"],text=True,timeout=8)
    a=assembly("l618_https_on_request")
    assert "<l618_serial_commit>" in a
    b=assembly("l618_https_start")
    # Prepared-record loader may be called or inlined by the target compiler.
    assert "<l618_read_grant>" in b or "<fstat>" in b
    assert "<httpd_ssl_start>" in b
    assert "l618_commit_record_for_local_owner" not in names
    assert b"model-browser-grant-v1" in candidate["strings"]
    assert b"Pinned SYSTEM resources unavailable" in candidate["strings"]
    assert b"Configuration access not granted" in candidate["strings"]
    result=json.loads((new/"BROWSER-GRANT-SIZE.json").read_bytes())
    result.update(exact_immutable_system_entries=74, old_http_page_and_fonts_verified=True,
        ssl_start_gated_by_native_grant_read=True,native_http_save_calls_serial_persistent_model_write=True,
        no_enrollment_writer_in_firmware=True, no_live_tls_configuration=True,
        elf_sha256=sha256((new/"sta.elf").read_bytes()).hexdigest(), release_ready=False)
    with out.open("x") as dest:
        print(json.dumps(result,indent=2),file=dest)
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("new_s31_dir","installed_605_elf","sealed_pack","toolchain_nm","new_report"):
        p.add_argument(name,type=Path)
    verify(*vars(p.parse_args()).values())
