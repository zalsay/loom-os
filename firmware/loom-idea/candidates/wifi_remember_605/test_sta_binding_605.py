"""Call the actual updated STA event binding with the existing fake SDK."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess

from render_source_605 import AT, exact, once, render

STA_TEST="5e384a6a60183f0f08ace74862734432acac1de83d0efa349dfb6afc5fd659ae"

def run(elf594, output):
    target,_,_=render(elf594)
    sta=target[target.index("#ifndef LOOM575_HOST"):target.index('#include "freertos/FreeRTOS.h"')]
    c=exact(AT.with_name("local_onboarding_575")/"test_sta_575.c",STA_TEST).decode()
    c=once(c," WIFI_AUTH_WPA2_PSK=19,WIFI_AUTH_OPEN=20"," WIFI_AUTH_WPA2_PSK=19,WIFI_AUTH_OPEN=20,WIFI_EVENT_STA_CONNECTED=21")
    c=once(c,"base==WIFI_EVENT && event==WIFI_EVENT_STA_DISCONNECTED","base==WIFI_EVENT && event==ESP_EVENT_ANY_ID")
    c=once(c,"    assert(!p && !listener_out && !atomic_load(&m575_lease));",
             "    assert(!p && !listener_out && !atomic_load(&m575_lease) && !atomic_load(&l605_associations));\n"
             "    wf(0,WIFI_EVENT,WIFI_EVENT_STA_CONNECTED,0);\n"
             "    assert(!listener_out && !atomic_load(&m575_lease) && atomic_load(&l605_associations)==1);")
    c=once(c,"    e.esp_netif=&sta;", "    assert(atomic_load(&l605_associations)==1);\n    e.esp_netif=&sta;")
    c=once(c,"    assert(!atomic_load(&m575_lease) && listener_down==2 && !p);",
             "    assert(!atomic_load(&m575_lease) && listener_down==2 && !p);\n"
             '    puts("PASS exact STA 605: no boot join, manual and RAM only, new association signalled, route ready only on approved IP.");')
    c=once(c,"#include <stdint.h>","#include <stdint.h>\n#include <stdio.h>")
    with TemporaryDirectory(prefix="loom605-sta-binding-") as temp:
        d=Path(temp)
        (d/"sta_575.inc").write_text(sta)
        src=d/"fixture.c"; src.write_text(c)
        binary=d/"test"
        subprocess.run(["/usr/bin/clang","-std=c11","-D_DARWIN_C_SOURCE","-Wall","-Wextra","-Werror",
                        "-I",d,src,"-o",binary],check=True,timeout=20)
        text=subprocess.check_output([binary],text=True,timeout=4)
    with output.open("x") as f: f.write(text)
if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("sealed_594",type=Path); cli.add_argument("new_report",type=Path)
    a=cli.parse_args()
    run(a.sealed_594.absolute(),a.new_report.absolute())
