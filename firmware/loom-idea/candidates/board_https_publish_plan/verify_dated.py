"""Check date routines in the actual sized ELF and retain the release gate."""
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

SYMBOLS={"mbedtls_platform_gmtime_r","mbedtls_x509_time_gmtime","mbedtls_x509_time_cmp",
         "mbedtls_x509_crt_verify_restartable","esp_tls_server_session_create","httpd_ssl_start"}


def verify(elf,baseline,pack,sdk,nm,output):
    app=elf/"sta.elf"
    headline=json.loads((elf/"COMBINED-BUDGET.json").read_bytes())
    date=json.loads((elf/"DATED-SDK-RELINK.json").read_bytes())
    assert date["exact_opt_in_added"]=="CONFIG_MBEDTLS_HAVE_TIME_DATE=1"
    assert date["client_cert_required"] and date["missing_system_resource_blocks_before_vfs_mount"]
    raw=zlib.decompress(pack.read_bytes(),-15)
    original=read_artifact(baseline,raw)
    verify=read_artifact(app,raw)
    assert original["sha256"]=="f7c8a805b98a898a002b68aa6be7e8289f756ffda92e3bebb5a97a0d6e3816cf"
    assert verify["checked"]==original["checked"] and verify["fonts"]==original["fonts"]
    assert verify["original_page"]==original["original_page"] and verify["embedded_pack"]==[]
    assert verify["html_page"]==[(AT.with_name("board_https_model_config")/"model_config.html").read_bytes()]
    native=subprocess.check_output([nm,"-S","--defined-only",app],text=True,timeout=10)
    actual={s[-1]:int(s[1],16) for line in native.splitlines() if len(s:=line.split())==4 and s[-1] in SYMBOLS}
    assert set(actual)==SYMBOLS and all(actual.values()),actual
    obj=nm.with_name("riscv32-esp-elf-objdump")
    utc_call=subprocess.check_output([obj,"--disassemble=mbedtls_x509_time_gmtime",app],text=True,timeout=8)
    assert "<mbedtls_platform_gmtime_r>" in utc_call
    chain,=[line.split()[-1] for line in native.splitlines()
            if line.split() and line.split()[-1].startswith("x509_crt_verify_restartable_ca_cb")]
    chain_calls=subprocess.check_output([obj,"--disassemble="+chain,app],text=True,timeout=8)
    assert "<time>" in chain_calls and "<mbedtls_x509_time_gmtime>" in chain_calls
    assert chain_calls.count("<mbedtls_x509_time_cmp>")>=2
    strings=verify["strings"]
    assert b"Pinned SYSTEM resources unavailable" in strings
    o=dict(certificate_validity_code_linked=True,date_functions_sizes=actual,
        trusted_time_source_configured=False,real_certificate_registered=False,authentication_runtime_tested_on_board=False,
        gate_before_system_mount_linked=True,system_assets_verified=74,baseline_html_and_fonts_unchanged=True,
        main_app_bytes=headline["sta_linked_bytes"],main_app_capacity_bytes=headline["main_app_capacity"],
        main_app_remaining_bytes=headline["actual_partition_remaining"],candidate_is_not_released=True,
        boot_and_model_write_not_verified_on_board=True,archive_no_candidate_binary=True,
        elf_hash=sha256(app.read_bytes()).hexdigest(),sdk_config_hash=sha256(sdk.read_bytes()).hexdigest(),
        board_accesses=0,nand_writes=0,flash_operations=0)
    assert o["sdk_config_hash"]==date["sdk_config_baseline_sha256"]
    with output.open("x") as f:
        print(json.dumps(o,indent=2),file=f)
    print(json.dumps(o,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("new_elf_dir","verified_605_elf","sealed_pack","base_sdkconfig_header","toolchain_nm","new_output"):
        p.add_argument(key,type=Path)
    verify(*vars(p.parse_args()).values())
