"""Offline 605 measurement; no firmware image, device access, or TLS listener."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

AT = Path(__file__).resolve().parent
EXPECTED_ELF = "f7c8a805b98a898a002b68aa6be7e8289f756ffda92e3bebb5a97a0d6e3816cf"
ALREADY_LINKED = ("httpd_register_uri_handler", "m575_save", "m575_load")
TLS = ("mbedtls_ssl_handshake", "mbedtls_ssl_setup", "mbedtls_ssl_read",
       "mbedtls_ssl_write", "mbedtls_ssl_handshake_server_step")
SEAM = """#include "model_profile_575.h"
extern int m575_key_id(void);
extern int m575_load(m575_profile_t *);
extern bool m575_save(const m575_profile_t *);
#include "model_submit.inc"
int measured_submit(const m575_profile_t *p, bool change) {
    return l616_model_submit(p,change);
}
"""


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(argv):
    return subprocess.check_output(argv,text=True,timeout=25)


def measure(elf,archive,compiler,path):
    assert sha(elf)==EXPECTED_ELF
    compiler=compiler.absolute()
    assert compiler.name=="riscv32-esp-elf-gcc"
    nm=compiler.with_name("riscv32-esp-elf-nm")
    size=compiler.with_name("riscv32-esp-elf-size")
    def symbols(p):
        rows=(line.split() for line in run([nm,"-S","--defined-only",p]).splitlines())
        return {r[-1]:int(r[1],16) for r in rows if len(r)==4}
    actual=symbols(elf)
    cache=symbols(archive)
    assert all(s in actual for s in ALREADY_LINKED) and not any(s in actual for s in TLS)
    refs={s:cache[s] for s in TLS}
    with TemporaryDirectory(prefix="loom-browser-target-scope-") as d:
        d=Path(d); src=d/"budget.c"; obj=d/"budget.o"
        src.write_text(SEAM)
        run([compiler,"-Oz","-mabi=ilp32","-march=rv32imafc_zicsr_zifencei",
             "-fstack-usage","-ffunction-sections","-fdata-sections","-Wall",
             "-Wextra","-Werror","-c","-I"+str(AT),
             "-I"+str(AT.with_name("local_onboarding_575")),src,"-o",obj])
        segments={r[0]:int(r[1]) for line in run([size,"-A",obj]).splitlines()
                  if len(r:=line.split())==3 and r[0].startswith(".text.") }
        assert set(segments)=={".text.l616_model_submit",".text.measured_submit"}
        stack=int(next(line for line in obj.with_suffix(".su").read_text().splitlines()
                       if "l616_model_submit" in line).split("\t")[1])
    report=dict(
        closure="static-only; actual HTTPS feature has not been linked or tested",
        baseline_elf_sha256=EXPECTED_ELF, sdk_archive_sha256=sha(archive),
        baseline_main_app_image_bytes=2029376, partition_capacity_bytes=2031616,
        baseline_spare_bytes=2240, sdk_tls_symbols_not_in_live_elf_bytes=refs,
        measured_save_code_bytes=segments[".text.l616_model_submit"],
        test_entry_bytes=segments[".text.measured_submit"], save_stack_frame_bytes=stack,
        save_stack_note="excludes callees", real_credentials_used=0,
        network_requests=0, hardware_accesses=0, firmware_writes=0,
    )
    with path.open("x") as out:
        print(json.dumps(report,indent=2),file=out)
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    args=argparse.ArgumentParser(description=__doc__)
    for name in ("verified_605_elf","sdk_mbedtls_archive","riscv32_gcc","new_report"):
        args.add_argument(name,type=Path)
    measure(*vars(args.parse_args()).values())
