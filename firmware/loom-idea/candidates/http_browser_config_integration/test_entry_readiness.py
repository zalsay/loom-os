"""Exercise the same C readiness and link rendering without networking."""
import ctypes as C
from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess
import tempfile

from measure_combined_entry import ENTRY, AT, public_source, secure_source
from derive_browser_listener import listener

FW=AT.parents[1]


class Discovery(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls=[]
    def handle_starttag(self,name,attrs):
        assert name not in {"form","input","script","iframe","textarea","object"}
        if name=="a": self.urls.extend(v for k,v in attrs if k=="href")


def run(out):
    with tempfile.TemporaryDirectory(prefix="loom-http-binding-check-") as temp:
        d=Path(temp); src=d/"fixture.c"; lib=d/"binding.dylib"
        src.write_text('''
#include "entry_ready_gate.inc"
#include "http_entry.inc"
static uint32_t current;
void discovered(uint32_t ip) { current=ip; }
void approved_tls_fully_ready(uint32_t ip) { l620_publish_https(ip); }
void lost(void) { loom_entry_https_invalidate(); }
int protected_route_order(void) { return loom_entry_https_ready_for(current); }
int public_route(char *out,int method,const char *path,bool body) {
    const uint8_t address[4]={(uint8_t)(current>>24),(uint8_t)(current>>16),
                              (uint8_t)(current>>8),(uint8_t)current};
    return l619_entry_html(out,address,loom_entry_https_ready_for(current),method,path,body);
}
''')
        subprocess.run(["/usr/bin/clang","-std=c11","-Wall","-Wextra","-Werror","-dynamiclib",
                        "-I",AT,"-I",ENTRY,src,"-o",lib],check=True,timeout=20)
        b=C.CDLL(str(lib))
        b.discovered.argtypes=b.approved_tls_fully_ready.argtypes=[C.c_uint32]
        b.public_route.argtypes=[C.POINTER(C.c_char),C.c_int,C.c_char_p,C.c_bool]
        a=int.from_bytes(bytes((192,168,32,7)),"big")
        n=int.from_bytes(bytes((192,168,32,8)),"big")
        def check(url=None,ready=False):
            out=C.create_string_buffer(1056)
            assert b.public_route(out,1,b"/loom/config",False)==200
            parser=Discovery()
            parser.feed(out.value.decode())
            assert parser.urls==([url] if url else [])
            assert bool(b.protected_route_order())==ready
            return out
        b.discovered(a)
        check()
        b.approved_tls_fully_ready(n)
        check()  # A separate listener or a past DHCP lease never authorizes this IP.
        b.approved_tls_fully_ready(a)
        x=check("https://192.168.32.7/loom/config",True)
        assert b.public_route(x,0,b"/loom/config",False)==405
        assert b.public_route(x,1,b"/loom/config?state=1",False)==404
        assert b.public_route(x,1,b"/loom/config",True)==400
        b.lost()
        check()
        b.discovered(n)
        check()
        b.approved_tls_fully_ready(n)
        check("https://192.168.32.8/loom/config",True)
        b.discovered(0)
        check()
        b.lost()
        check()

    src=public_source((AT.with_name("idea_sta_budget_571")/"sta_static.c").read_text())
    assert src.index("loom_entry_https_invalidate();")<src.index("httpd_stop(listener)")
    assert "loom_public_config_page" in src and "l619_send_readonly(req,address,true)" in src
    secure=secure_source(listener())
    assert secure.index("l620_publish_https(ip.ip.addr)")>secure.index("httpd_register_uri_handler")
    assert secure.index("loom_entry_https_invalidate();")<secure.index("httpd_ssl_stop(")
    assert secure.index("loom_entry_https_ready_for(l618_https_setup->valid_for_ip)")<secure.index("l618_serial_commit(body,n)")
    summary=dict(outcome="PASS", scenarios=12, same_active_ipv4_required=True,
        no_link_for_boot_invalid_or_other_address=True, public_http_write_refused=True,
        sta_loss_closes_discovery_and_new_save=True, existing_605_guide_fallback_present=True,
        no_device_or_network_access=True, no_firmware_writes=True)
    with out.open("x") as f:
        print(json.dumps(summary,indent=2),file=f)
    print(json.dumps(summary,indent=2))


if __name__=="__main__":
    import sys
    run(Path(sys.argv[1]))
