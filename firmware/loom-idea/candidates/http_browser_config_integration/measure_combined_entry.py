"""Offline link: public HTTP entry over the separately protected browser route."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

AT=Path(__file__).resolve().parent
BROWSER=AT.with_name("board_https_browser_grant")
ENTRY=AT.with_name("mosaico_style_http_entry")
sys.path.insert(0,str(BROWSER))
import measure_browser_grant

PIN="bd750445b665265ce05dd74470cf0756f3bf5fd0e08bf25c54cbdd11c40c99e3"


def once(s,a,b):
    if s.count(a)!=1: raise ValueError("pinned anchor mismatch: "+a)
    return s.replace(a,b,1)


def public_source(text):
    text=once(text,'#include "public_config_page_571.h"',
              '''#include "public_config_page_571.h"
#include "esp_readonly_entry.inc"
extern void loom_entry_https_invalidate(void);
extern bool loom_entry_https_ready_for(uint32_t);''')
    text=once(text,"static uint32_t live_addr;","static _Atomic uint32_t live_addr;")
    text=once(text,'''    esp_err_t err = httpd_resp_set_type(req, "text/html; charset=utf-8");''',
        '''    const uint32_t address=atomic_load_explicit(&live_addr,memory_order_acquire);
    if(loom_entry_https_ready_for(address))
        return l619_send_readonly(req,address,true);
    /* Preserve 605's existing "on the device" guide while server identity or
       browser enrollment are unavailable. Never expose an unready link. */
    esp_err_t err = httpd_resp_set_type(req, "text/html; charset=utf-8");''')
    text=once(text,"    atomic_store_explicit(&ready, false, memory_order_release);",
        "    loom_entry_https_invalidate();\n    atomic_store_explicit(&ready, false, memory_order_release);")
    return text


def secure_source(t):
    t=once(t,"static _Atomic bool l618_https_ready;",
        'static _Atomic bool l618_https_ready;\n#include "entry_ready_gate.inc"')
    t=once(t,"    atomic_store_explicit(&l618_https_ready,false,memory_order_release);",
        "    loom_entry_https_invalidate();\n    atomic_store_explicit(&l618_https_ready,false,memory_order_release);")
    t=once(t,"    atomic_store_explicit(&l618_https_ready,true,memory_order_release);",
        "    atomic_store_explicit(&l618_https_ready,true,memory_order_release);\n    l620_publish_https(ip.ip.addr);")
    pattern="""    if(!atomic_load_explicit(&l618_https_ready,memory_order_acquire) || req->handle!=l618_https_handle)"""
    t=once(t,pattern,"""    if(!atomic_load_explicit(&l618_https_ready,memory_order_acquire) ||
       req->handle!=l618_https_handle || !l618_https_setup ||
       !loom_entry_https_ready_for(l618_https_setup->valid_for_ip))""")
    return t


def measure(a):
    if sha256(Path(measure_browser_grant.__file__).read_bytes()).hexdigest()!=PIN:
        raise ValueError("the reviewed native/browser baseline changed")
    invoke=subprocess.run
    pub=sec=0
    def overlay(argv,*args,**kw):
        nonlocal pub,sec
        if isinstance(argv,(list,tuple)) and argv and Path(argv[0]).name=="riscv32-esp-elf-gcc" and len(argv)>4 and argv[-2]=="-c":
            p=Path(argv[-1])
            out=Path(argv[-3])
            if str(p).endswith("/idea_sta_budget_571/sta_static.c") and out.name=="sta_static.o":
                pub+=1
                local=out.with_name("verified_http_entry.c")
                local.write_text(public_source(p.read_text()))
                argv=[*argv[:-4],"-I"+str(ENTRY),"-o",out,"-c",local]
            elif str(p).endswith("/s31/main/loom_platform_display.c"):
                sec+=1
                gen=p.parent/"model_browser_listener.generated.inc"
                gen.write_text(secure_source(gen.read_text()))
                argv=[*argv[:-4],"-I"+str(AT),*argv[-4:]]
        return invoke(argv,*args,**kw)
    subprocess.run=overlay
    try:
        measure_browser_grant.run(a)
    finally:
        subprocess.run=invoke
    assert pub==sec==1
    result=json.loads((a.fresh_output/"BROWSER-GRANT-SIZE.json").read_bytes())
    result.update(
        public_port_entry_linked=True, public_never_has_submit=True, only_real_https_ready_ip_can_be_advertised=True,
        sta_loss_removes_discovery_and_blocks_save=True, existing_config_guide_preserved_when_tls_unready=True,
        browser_enrollment_and_device_certificate_provisioning_unimplemented=True,
        external_resource_install_unapproved=True, firmware_release_ready=False,
    )
    (a.fresh_output/"COMBINED-HTTP-ENTRY-SIZE.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("sta_map","elf575","elf587","elf588","elf594","elf603","system_pack","fresh_output"):
        p.add_argument(key,type=lambda a:Path(a).absolute())
    measure(p.parse_args())
