"""Link the unchanged 605 base with external SYSTEM and dormant new listener."""
import argparse
from hashlib import sha256
from pathlib import Path
import json
import subprocess
import sys

AT=Path(__file__).resolve().parent
sys.path.insert(0,str(AT.with_name("board_https_model_config")))
import measure_tls_link
from derive_browser_listener import listener

PIN="cdb21a9a5c43fb213490c1d1b7d2fa393142de51bb558b439c6ee9d6782b6cec"


def run(a):
    if sha256(Path(measure_tls_link.__file__).read_bytes()).hexdigest()!=PIN:
        raise ValueError("The reviewed offline link harness changed")
    a.external=True
    orig=subprocess.run
    seen=0
    def overlay(argv,*args,**kw):
        nonlocal seen
        if isinstance(argv,(list,tuple)) and argv and Path(argv[0]).name=="riscv32-esp-elf-gcc" and len(argv)>4 and argv[-2]=="-c":
            source=Path(argv[-1])
            if str(source).endswith("/s31/main/loom_platform_display.c"):
                seen+=1
                (source.parent/"model_browser_listener.generated.inc").write_text(listener())
                ui=source.parent/"ui_575.inc"
                content=ui.read_text()
                start='__attribute__((noinline))\nstatic void m584_storage_worker(void *arg) {\n    m584_storage_job *job=arg;'
                assert content.count(start)==1
                content=content.replace(start,'''#include "model_store_serial.inc"
__attribute__((noinline))
static void m584_storage_worker(void *arg) {
    m584_storage_job *job=arg;
    const bool model=job->operation!=2 && job->operation!=3;
    const bool admitted=!model || l618_claim_model();
    if(!admitted) {
        job->result=job->operation==1 ? 0 : M575_UNAVAILABLE;
    } else {''',1)
                mark='    atomic_store_explicit(&job->done,true,memory_order_release);'
                assert content.count(mark)==1
                content=content.replace(mark,'''        if(model) l618_release_model();
    }
'''+mark,1)
                ui.write_text(content)
                s=source.read_text()
                old='#include "esp_config_listener.inc"'
                assert s.count(old)==1
                s=s.replace(old,'#include "model_browser_grant.inc"\n#include "esp_grant_storage_read.inc"\n'
                                    '#include "model_commit_serial.inc"\n'
                                    '#include "model_browser_listener.generated.inc"')
                s=s.replace('&loom_https_start','&l618_https_start').replace('&loom_https_stop','&l618_https_stop')
                s=s.replace('{loom_https_start,loom_https_stop,loom_form_submit}',
                            '{l618_https_start,l618_https_stop,l618_serial_commit}')
                s=s.replace('const loom_https_vetted_setup *','const l618_https_vetted_setup *')
                prior='        ESP_LOGW(TAG, "Fixed SYSTEM resource not readable: %d", (int)result);'
                assert s.count(prior)==1
                s=s.replace(prior,'''        loom_diag_note_esp(failure, LOOM_PHASE_SYSTEM_VFS, ESP_ERR_INVALID_STATE);
        ESP_LOGE(TAG, "Pinned SYSTEM resources unavailable: %d", (int)result);
        return LOOM_FAILED;''')
                source.write_text(s)
                argv=[*argv[:-4],"-I"+str(AT),*argv[-4:]]
        return orig(argv,*args,**kw)
    subprocess.run=overlay
    try:
        measure_tls_link.measure(a)
    finally:
        subprocess.run=orig
    assert seen==1
    info=json.loads((a.fresh_output/"COMBINED-BUDGET.json").read_bytes())
    report=dict(mode="new server-auth TLS + dedicated browser grant; previous dated mTLS unchanged",
        main_app_bytes=info["sta_linked_bytes"],main_app_capacity=info["main_app_capacity"],
        remaining_bytes=info["actual_partition_remaining"],native_credential_gate_linked=True,
        native_save_form_decoder_linked=True,firmware_has_real_credentials=False,
        native_model_save_serialized_with_board_settings=True,
        production_identity_provisioner_and_listener_start_connected=False,device_io=0)
    (a.fresh_output/"BROWSER-GRANT-SIZE.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("sta_map","elf575","elf587","elf588","elf594","elf603","system_pack","fresh_output"):
        p.add_argument(name,type=lambda a:Path(a).absolute())
    run(p.parse_args())
