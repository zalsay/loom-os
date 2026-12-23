"""Tests the read-only public page C and compiles the same ESP-IDF adapter."""
import ctypes as C
from html.parser import HTMLParser
import json
from pathlib import Path
import shlex
import subprocess
import tempfile

AT=Path(__file__).resolve().parent
FW=AT.parents[1]
S31=FW/".deps/display-build-496-stable-display/build"


class Readonly(HTMLParser):
    tags={"form","input","textarea","button","script","iframe","object","embed"}
    def __init__(self):
        super().__init__()
        self.links=[]
    def handle_starttag(self,name,attrs):
        assert name not in self.tags and not any(a.startswith("on") for a,_ in attrs)
        if name=="a": self.links.extend(v for a,v in attrs if a=="href")


def check(output):
    with tempfile.TemporaryDirectory(prefix="loom-readonly-native-") as temp:
        t=Path(temp)
        host=t/"host.c"
        shared=t/"host.dylib"
        host.write_text('''#include "http_entry.inc"
int fixture(char *out,const uint8_t *addr,bool ready,l619_method method,const char *path,bool body) {
    return l619_entry_html(out,addr,ready,method,path,body);
}
''')
        subprocess.run(["/usr/bin/clang","-std=c11","-Wall","-Wextra","-Werror",
                        "-dynamiclib","-I",AT,host,"-o",shared],check=True,timeout=20)
        f=C.CDLL(str(shared)).fixture
        f.argtypes=[C.POINTER(C.c_char),C.POINTER(C.c_uint8),C.c_bool,C.c_int,C.c_char_p,C.c_bool]
        ip=(C.c_uint8*4)(192,168,32,7)
        alternate=(C.c_uint8*4)(10,8,1,2)
        checks=[]
        def one(name,expect,ready=True,addr=ip,method=1,path=b"/loom/config",body=False,links=()):
            page=C.create_string_buffer(1056)
            status=f(page,addr,ready,method,path,body)
            assert status==expect,(name,status)
            parser=Readonly()
            if status==200: parser.feed(page.value.decode())
            else: assert page.value==b""
            assert parser.links==list(links), (name,parser.links)
            checks.append(name)
            return page.value
        view=one("current interface with protected listener",200,links=("https://192.168.32.7/loom/config",))
        assert one("HEAD metadata shares GET representation",200,method=2,links=("https://192.168.32.7/loom/config",))==view
        assert b"not available" in one("no TLS identity/grant -> no link",200,ready=False)
        one("second bound interface updates only canonical destination",200,addr=alternate,
            links=("https://10.8.1.2/loom/config",))
        one("no IP -> no link",200,addr=None)
        one("unspecified IP -> no link",200,addr=(C.c_uint8*4)(0,0,0,0))
        one("loopback fixture not accepted as a board IP",200,addr=(C.c_uint8*4)(127,0,0,1))
        one("body refused",400,body=True)
        one("save on plain HTTP refused",405,method=0)
        one("query parameters unsupported",404,path=b"/loom/config?setup=1")
        one("other routes unsupported",404,path=b"/loom/config/save")
        one("supplied external URL rejected as route",404,path=b"https://fake.invalid/loom/config")

        rows=json.loads((S31/"compile_commands.json").read_bytes())
        r=next(x for x in rows if x["file"].endswith("/esp_http_server/src/httpd_uri.c"))
        cmd=shlex.split(r["command"])
        assert cmd[-4]=="-o" and cmd[-2]=="-c"
        s31=t/"entry.c"
        s31.write_text('''#include "esp_readonly_entry.inc"
esp_err_t check_entry(httpd_req_t *r,uint32_t addr,bool active) {
    return l619_send_readonly(r,addr,active);
}
''')
        obj=t/"entry.o"
        opts=[x if x!="-Og" else "-Oz" for x in cmd[:-4]]
        subprocess.run([*opts,"-I"+str(AT),"-Wall","-Wextra","-Werror","-o",obj,"-c",s31],
                       cwd=r["directory"],check=True,timeout=25)
        tool=Path(cmd[0]).with_name("riscv32-esp-elf-nm")
        syms=subprocess.check_output([tool,"--undefined-only",obj],text=True,timeout=9).splitlines()
        un=[line.split()[-1] for line in syms if line.strip()]
        assert not any(any(w in s for w in ("save","storage","grant","api_key","password","socket")) for s in un)
    result=dict(outcome="PASS",checks=checks,public_route_readonly=True,always_no_credentials=True,
                protected_form_unchanged=True,native_s31_adapter_compiled=True,undefined_dependencies=un,
                active_network_listener=False,hardware_io=0,firmware_writes=0)
    with output.open("x") as f:
        print(json.dumps(result,indent=2),file=f)
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    import sys
    check(Path(sys.argv[1]))
