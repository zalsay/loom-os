"""macOS WebKit: submit the exact linked form to the host build of the C handler."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from link_606 import AT, elf_resources

# Use the fake SDK from the unit test to exercise the registered handler.
BRIDGE = r'''
#define main fixture_test
#include "test_sta_static_606.c"
#undef main
int main(int argc, char **argv) {
    assert(argc==3);
    net_up=assoc=true;
    ip=0x0100007f;
    assert(loom_config_static_sta_ready(&st)==ESP_OK);
    char body[LOOM_CONFIG_FORM_MAX+1]={0};
    size_t n=fread(body,1,sizeof body,stdin);
    assert(n>0 && n<sizeof body);
    httpd_req_t post={.uri="/loom/config",.method=HTTP_POST,.content_type=argv[1],
                      .body=body,.content_len=n};
    assert(regs[2].handler(&post)==ESP_OK && status==200 && sent);
    m575_profile_t p;
    assert(m575_load(&p)==M575_OK && !strcmp(p.key,"test-only-WebKit-fixture-key"));
    assert(!strcmp(p.endpoint,"https://models.invalid/v1") && p.provider==M575_OPENAI);
    assert(!strcmp(p.model,argv[2]) && p.effort==(!strcmp(argv[2],"o3")?2:3));
    assert(fwrite(sent,1,sent_len,stdout)==sent_len);
}
'''


def run(elf, work):
    page = elf_resources(elf)[3]
    bridge = work/"bridge.c"
    bridge.write_text(BRIDGE)
    subprocess.run(["cc", "-I", AT, bridge, "-o", work/"bridge"], check=True, timeout=25)
    # Reuse only the synthetic save/keep interactions. No certificates or enrollment.
    fixture = AT.with_name("board_https_browser_grant")/"WebKitConfigFixture.swift"
    code = fixture.read_text()
    code = code[:code.index('        let path =')] + '        let path = "/loom/config"\n' + code[code.index('        guard let url'): ]
    code = code[:code.index("    func webView(_ view: WKWebView, didReceive")] + code[code.index("    func webView(_ view: WKWebView, didFinish"):]
    code = code[:code.index("        guard args.count")] + '''
        guard args.count==3, let url=URL(string:args[1]), url.host=="127.0.0.1",
              url.scheme=="http", url.port != nil else {exit(2)}
        let mode=args[2]
        let ca:SecCertificate?=nil
''' + code[code.index("        let app=NSApplication.shared"):]
    source = work/"Test.swift"
    source.write_text(code)
    subprocess.run(["swiftc", "-parse-as-library", source, "-o", work/"form"], check=True, timeout=45)
    saved = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path != "/loom/config":
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)

        def do_POST(self):
            self.connection.settimeout(3)
            n = int(self.headers.get("Content-Length", 0))
            if self.path != "/loom/config" or not 0 < n <= 1280 or len(saved) >= 2:
                return self.send_error(400)
            name = ("o3", "o3-mini")[len(saved)]
            result = subprocess.run([work/"bridge", self.headers["Content-Type"], name],
                                    input=self.rfile.read(n), cwd=work, stdout=subprocess.PIPE,
                                    check=True, timeout=5)
            saved.append(name)
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(result.stdout)

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for mode in ("save", "keep"):
                subprocess.run([work/"form", f"http://127.0.0.1:{server.server_port}", mode],
                               cwd=work, check=True, timeout=16)
        finally:
            server.shutdown()
            thread.join()
    assert saved == ["o3", "o3-mini"]
    print("PASS WebKit: linked gzip page, form POST, C save, separate-process reopen and keep key")


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        run(Path(sys.argv[1]).absolute(), Path(temp))
