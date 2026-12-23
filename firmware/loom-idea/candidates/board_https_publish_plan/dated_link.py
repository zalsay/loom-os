"""S31 external-resource size probe with ESP-IDF's real X.509 date checks."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

AT=Path(__file__).resolve().parent
sys.path.insert(0,str(AT.with_name("board_https_model_config")))
import measure_tls_link

FW=AT.parents[1]
FROZEN=FW/".deps/display-build-496-stable-display/build"
TF_CORE="esp-idf/mbedtls/mbedtls/tf-psa-crypto/core/libtfpsacrypto.a"
TF_PLATFORM="esp-idf/mbedtls/mbedtls/tf-psa-crypto/platform/libplatform.a"
APPROVED={
    "esp-idf/mbedtls/mbedtls/library/libmbedx509.a",
    "esp-idf/mbedtls/mbedtls/library/libmbedtls.a",
    TF_CORE,
    "esp-idf/mbedtls/libmbedtls.a",
    "esp-idf/esp-tls/libesp-tls.a",
    "esp-idf/esp_https_server/libesp_https_server.a",
}


def date_archives(scratch):
    bd=FROZEN
    cfg=bd/"config/sdkconfig.h"
    content=cfg.read_text()
    assert '#define CONFIG_MBEDTLS_HAVE_TIME 1' in content
    assert "CONFIG_MBEDTLS_HAVE_TIME_DATE" not in content
    assert "CONFIG_ESP_TLS_SERVER_MIN_AUTH_MODE_OPTIONAL" not in content
    rows=json.loads((bd/"compile_commands.json").read_text())
    all_objects={}
    work=[]
    for row in rows:
        arg=shlex.split(row["command"])
        if len(arg)<5 or arg[-4]!="-o" or arg[-2]!="-c" or not row["file"].endswith(".c"):
            continue
        packet=Path(arg[-3]); parts=packet.parts
        if "CMakeFiles" not in parts:
            continue
        i=parts.index("CMakeFiles")
        if len(parts)<=i+2:
            continue
        tag=parts[i+1].removesuffix(".dir").removeprefix("__idf_")
        ident=str(Path(*parts[:i])/f"lib{tag}.a")
        # The target's link line uses the vendor's merged TF-PSA archive.
        # Its platform and core component objects share that output archive.
        if ident==TF_PLATFORM:
            ident=TF_CORE
        if ident not in APPROVED:
            continue
        key=(ident,packet.name)
        if key in all_objects:
            raise ValueError("ambiguous official component member")
        dst=scratch/ident.replace("/","_")/packet.name
        dst.parent.mkdir(exist_ok=True)
        all_objects[key]=dst
        work.append((arg,Path(row["directory"]),dst))
    if len(work)<35 or {k[0] for k in all_objects}!=APPROVED:
        raise ValueError("SDK cached link variant changed")
    with ThreadPoolExecutor(max_workers=6) as pool:
        def compile(row):
            args,cwd,obj=row
            fresh=[*args[:-4],"-DCONFIG_MBEDTLS_HAVE_TIME_DATE=1","-o",obj,"-c",args[-1]]
            subprocess.run(fresh,cwd=cwd,timeout=45,check=True,capture_output=True)
        list(pool.map(compile,work))
    ar=Path(work[0][0][0]).with_name("riscv32-esp-elf-ar")
    replacements={}
    for ident in sorted(APPROVED):
        existing=bd/ident
        staged=scratch/ident.replace("/","_")
        archive=scratch/("dated_"+ident.replace("/","_"))
        shutil.copyfile(existing,archive)
        listing=subprocess.check_output([ar,"t",archive],text=True,timeout=8).splitlines()
        members=sorted(staged.glob("*.obj"))
        assert members and all(listing.count(m.name)==1 for m in members)
        subprocess.run([ar,"r",archive,*members],check=True,timeout=10)
        replacements[ident]=str(archive)
    print("Real SDK archive overlay with certificate date validation",len(work),"C objects",flush=True)
    return replacements, frozenset(all_objects), cfg, content


def run(a):
    a.external=True
    old_run=subprocess.run
    with TemporaryDirectory(prefix="loom-dated-x509-archives-") as tmp:
        replacements, actual, cfg, old_content=date_archives(Path(tmp))
        actual_links=0
        boot_gate_patched=0
        def with_dates(argv,*args,**kwargs):
            nonlocal actual_links,boot_gate_patched
            if isinstance(argv,(list,tuple)) and argv and Path(argv[0]).name=="riscv32-esp-elf-gcc" and len(argv)>4 and argv[-2]=="-c":
                source=Path(argv[-1])
                if str(source).endswith("/s31/main/loom_platform_display.c"):
                    old='        ESP_LOGW(TAG, "Fixed SYSTEM resource not readable: %d", (int)result);'
                    new='''        loom_diag_note_esp(failure, LOOM_PHASE_SYSTEM_VFS, ESP_ERR_INVALID_STATE);
        ESP_LOGE(TAG, "Pinned SYSTEM resources unavailable: %d", (int)result);
        return LOOM_FAILED;'''
                    text=source.read_text()
                    assert text.count(old)==1
                    source.write_text(text.replace(old,new,1))
                    boot_gate_patched+=1
            if isinstance(argv,(list,tuple)) and argv and Path(argv[0]).name=="riscv32-esp-elf-g++" and any(
                str(v).startswith("-Wl,--Map=") and str(v).endswith("/504.map") for v in argv
            ):
                missing=set(replacements)-set(argv)
                if missing: raise ValueError("exact SDK link no longer includes: "+", ".join(sorted(missing)))
                actual_links+=1
                argv=[replacements.get(v,v) for v in argv]
            return old_run(argv,*args,**kwargs)
        subprocess.run=with_dates
        try:
            measure_tls_link.measure(a)
        finally:
            subprocess.run=old_run
        assert actual_links==boot_gate_patched==1 and cfg.read_text()==old_content
        report=dict(
            sdk_config_baseline_sha256=sha256(old_content.encode()).hexdigest(),
            exact_opt_in_added="CONFIG_MBEDTLS_HAVE_TIME_DATE=1",
            official_c_objects_recompiled=len(actual), official_archives_relinked=sorted(replacements),
            client_cert_required=True, existing_sdk_files_unmodified=True,
            missing_system_resource_blocks_before_vfs_mount=True,
            device_clock_attested=False, deployed=False, board_io=0,
        )
        (a.fresh_output/"DATED-SDK-RELINK.json").write_text(json.dumps(report,indent=2)+"\n")
        print(json.dumps(report,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("sta_map","elf575","elf587","elf588","elf594","elf603","system_pack","fresh_output"):
        p.add_argument(name,type=lambda a:Path(a).absolute())
    run(p.parse_args())
