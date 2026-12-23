"""Exercise unchanged STA and the linked read-only page with fake SDK calls only."""
import argparse
import gzip
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from link_603 import AT, elf_resources, exact, once

SETUP=AT.with_name("local_onboarding_575")
ROUTE=AT.with_name("idea_sta_budget_571")
PIN={
    "test_sta_575.c":"5e384a6a60183f0f08ace74862734432acac1de83d0efa349dfb6afc5fd659ae",
    "sta_575.inc":"27c64f249260e01d81eb147ef77ffaa3a48e53bb914b5a904e803cec8084c090",
    "index.html":"793f8b7e35df62f50ab9d1ac87844a3f2bde3bb854fac9f84c9790208de324f3",
    "test_sta_static.c":"98d85d9c605ed2458b54dd769c7b20adcaf5508b208213f3056e969212011df6",
    "sta_static.c":"bd48f928ef4c5b41abd13ef3e4fdb2b43dc03c1176a6cd4d463779473486ff1e",
}

class PublicOnly(HTMLParser):
    def handle_starttag(self, tag, attrs):
        assert tag not in ("form","input","script","iframe","textarea","button","link","video","object","embed","img")
        assert all(not key.startswith("on") for key,_ in attrs)

def run(elf, report):
    _,_,_,packed=elf_resources(elf)
    page=exact(SETUP/"index.html", PIN["index.html"])
    assert gzip.decompress(packed)==page
    PublicOnly().feed(page.decode())
    assert b"Settings" in page and b"AI Model" in page
    with TemporaryDirectory(prefix="loom603-onboarding-") as raw:
        work=Path(raw)
        for file in ("test_sta_575.c","sta_575.inc"):
            (work/file).write_bytes(exact(SETUP/file,PIN[file]))
        (work/"sta_static.c").write_bytes(exact(ROUTE/"sta_static.c",PIN["sta_static.c"]))
        c=exact(ROUTE/"test_sta_static.c",PIN["test_sta_static.c"]).decode()
        c=once(c, '#include "sta_static.c"', '''static unsigned encoded;
static esp_err_t httpd_resp_set_hdr(httpd_req_t *r,const char *n,const char *v) {
    (void)r;
    assert(!strcmp(n,"Content-Encoding") && !strcmp(v,"gzip"));
    ++encoded;
    return ESP_OK;
}
#include "sta_static.c"''')
        c=once(c, '    request.method=HTTP_HEAD;',
             '    assert(encoded==1 && sent==(const char *)loom_public_config_page);\n    request.method=HTTP_HEAD;')
        c=once(c, '    request.method=HTTP_POST;', '    assert(encoded==2);\n    request.method=HTTP_POST;')
        (work/"test_sta_static.c").write_text(c)
        (work/"public_config_page_571.h").write_text(
            "#define LOOM_CFG_PUBLIC_GZIP 1\nstatic const unsigned char loom_public_config_page[]={"
            +",".join(str(x) for x in packed)+"};\n")
        for file in ("esp_http_server.h","esp_netif.h","esp_wifi.h","lwip/sockets.h"):
            p=work/file
            p.parent.mkdir(exist_ok=True)
            p.touch()
        for name in ("test_sta_575","test_sta_static"):
            binary=work/name
            subprocess.run(["/usr/bin/clang","-std=c11","-D_DARWIN_C_SOURCE","-Wall","-Wextra","-Werror",
                            "-I",work,work/(name+".c"),"-o",binary],check=True,timeout=20)
            subprocess.run([binary],check=True,timeout=5)
    proof={"version":603,"elf_sha256":sha256(elf.read_bytes()).hexdigest(),"linked_static_page_sha256":PIN["index.html"],
           "explicit_wifi_sta_with_ram_credentials_only":True,"no_start_on_boot_or_page_entry":True,
           "listen_only_bound_associated_sta_with_address":True,"loss_stops_service":True,
           "fake_sdk_only":True,"exact_get_head_and_gzip_from_elf":True,
           "post_has_no_write_handler":True,"no_real_network_or_secrets":True}
    with report.open("x") as f:
        f.write(json.dumps(proof,indent=2)+"\n")

if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("elf",type=Path)
    cli.add_argument("new_report",type=Path)
    a=cli.parse_args()
    run(a.elf.absolute(),a.new_report.absolute())
