"""Measure a possible ordinary retained-Vibe precursor, no state changes."""
import argparse
import json
from pathlib import Path
import subprocess

from dated_link import measure_tls_link

AT=Path(__file__).resolve().parent


def measure(a):
    invoke=subprocess.run
    hooks=0
    def scoped(argv,*args,**kwargs):
        nonlocal hooks
        if isinstance(argv,(list,tuple)) and argv and Path(argv[0]).name=="riscv32-esp-elf-gcc" and len(argv)>4 and argv[-2]=="-c":
            source=Path(argv[-1])
            if str(source).endswith("/s31/components/loom_system_assets/loom_system_assets.c"):
                hooks+=1
                with source.open("a") as f:
                    f.write('''
#include "stage_release_vfs.inc"
_Static_assert(sizeof loom_system_deflate == L617_BYTES,"embedded staging payload version");
static l617_result l617_dormant_staging_callback(void) {
    return l617_from_confirmed_local_worker(&loom_system_deflate);
}
/* Retain only for sizing. No production UI, USB, boot or runtime installs it. */
__attribute__((used,retain)) static l617_result (*const l617_measure_entry)(void)=l617_dormant_staging_callback;
''')
                argv=[*argv[:-4],"-I"+str(AT),*argv[-4:]]
        return invoke(argv,*args,**kwargs)
    subprocess.run=scoped
    try:
        # No added TLS and nothing external: the potential precursor remains
        # self-booting with the exact original resources embedded.
        measure_tls_link.link_605_compact.build(a.sta_map,a.elf575,a.elf587,a.elf588,a.elf594,a.elf603,
                                                a.system_pack,a.fresh_output)
    finally:
        subprocess.run=invoke
    assert hooks==1
    summary=json.loads((a.fresh_output/"COMBINED-BUDGET.json").read_bytes())
    result=dict(main_app_bytes=summary["sta_linked_bytes"],main_app_capacity=summary["main_app_capacity"],
        remaining_bytes=summary["actual_partition_remaining"], previous_exact_embedded_resources_verified=True,
        proposed_release_stage_worker_measured=True, ui_authorized_entry_integrated=False,
        upgrade_or_device_run=False)
    (a.fresh_output/"PRECURSOR-BUDGET.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("sta_map","elf575","elf587","elf588","elf594","elf603","system_pack","fresh_output"):
        p.add_argument(n,type=lambda a:Path(a).absolute())
    measure(p.parse_args())
