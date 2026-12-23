"""Apply the 643 production changes to the original virtual radio suite."""
from resident import HERE,once,wifi,assets
import sys
radio=HERE.with_name('wifi_autojoin_629')
sys.path.insert(0,str(radio))
src=(radio/'test.py').read_text()
src=once(src,'    integrate(main)','''    integrate(main)
    wifi(main)
    shutil.copyfile(candidate/'bridge.h',d/'bridge.h')''')
src=once(src,"    shutil.copyfile(HERE/'test.c',d/'test.c')","    (d/'test.c').write_text(checks)")
c=(radio/'test.c').read_text()
c=once(c,'#include "wifi.inc"','static unsigned offline;\nvoid h643_offline(void) { ++offline; }\n#include "wifi.inc"')
c=assets.span(c,'    lease(&sta,1);assert(step(&s)==portMAX_DELAY','    wifi(NULL,WIFI_EVENT,WIFI_EVENT_STA_DISCONNECTED,NULL);','''    lease(&sta,1);
    assert(step(&s)==portMAX_DELAY && loom629_wifi_status()==0x302 && web==1);
    assert(step(&s)==portMAX_DELAY && web==1);
    puts("PASS first launch auto-joins and serves HTTP without UI; idle requires no polling");
    web_fail=true; lease(&sta,2);
    assert(step(&s)==5000 && loom629_wifi_status()==0x102);
    assert(step(&s)==5000 && connects==1);
    web_fail=false;
    assert(step(&s)==portMAX_DELAY && loom629_wifi_status()==0x302 && connects==1);
    puts("PASS failed bind retries after 5s without rejoining Wi-Fi");
''')
c=once(c,'    now=1999999;', '    assert(offline==1 && !web);\n    now=1999999;')
c=once(c,'    puts("PASS link loss','    assert(web && loom629_wifi_status()==0x302);\n    puts("PASS link loss')
c=once(c,'==0x103','==0x303')
c=once(c,'disconnects==old+1','disconnects==old+1 && !web && offline==2')
exec(compile(src,'radio-simulation','exec'),dict(wifi=wifi,checks=c,candidate=HERE))
