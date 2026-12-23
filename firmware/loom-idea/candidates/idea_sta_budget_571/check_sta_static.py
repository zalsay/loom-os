"""Cross-compile the dormant, immutable HTTP slice, and pin what it is allowed to call."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shlex
import subprocess
from tempfile import TemporaryDirectory

CAND = Path(__file__).resolve().parent
REPO = CAND.parents[3]
BASE = CAND.parents[1] / ".deps/display-build-496-stable-display"
ARCH = REPO / ("copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录/"
               "2026-12-18-ep04-config-570-local-preview")
PAGE_PIN = "72cbec890e175cf6e0db1dfb58082aee3dc2c265613f0149ca7dee924bc68fb9"


def check(report):
    page = (ARCH / "index.html").read_bytes()
    assert sha256(page).hexdigest() == PAGE_PIN
    db = json.loads((BASE / "build/compile_commands.json").read_bytes())
    candidates = [x for x in db if x["file"].endswith("/esp_http_server/src/httpd_main.c")]
    base, = candidates
    args = shlex.split(base["command"])
    assert args[-4] == "-o" and args[-2:] == ["-c", base["file"]]
    sdk = Path(base["file"]).parents[3]
    parser = (sdk / "components/esp_http_server/src/httpd_txrx.c").read_text()
    send = parser.split("esp_err_t httpd_resp_send(httpd_req_t *r", 1)[1].split("esp_err_t httpd_resp_send_chunk",1)[0]
    assert "Content-Length: %d" in send and "if (buf && buf_len)" in send
    listener = (sdk / "components/esp_http_server/src/httpd_main.c").read_text()
    assert "SO_BINDTODEVICE" in listener and "Failed to bind to interface" in listener
    headers = {x for x in args if x.startswith("-I")}
    for suffix in ("/esp_netif/lwip/esp_netif_lwip.c", "/esp_wifi/src/wifi_init.c"):
        rows = [x for x in db if x["file"].endswith(suffix)]
        for row in rows:
            headers.update(x for x in shlex.split(row["command"]) if x.startswith("-I"))
    with TemporaryDirectory(prefix="loom-571-static-check-") as tmp:
        folder = Path(tmp)
        inc = folder / "public_config_page_571.h"
        inc.write_text("static const unsigned char loom_public_config_page[] = {\n" +
            "\n".join("  " + ", ".join(f"0x{b:02x}" for b in page[i:i+24]) + ","
                      for i in range(0, len(page), 24)) + "\n};\n")
        obj = folder / "sta_static.o"
        cmd = [*args[:-4], *sorted(headers), "-I"+str(folder), "-Oz", "-Werror",
               "-o", obj, "-c", CAND / "sta_static.c"]
        subprocess.run(cmd, cwd=base["directory"], check=True, timeout=35)
        nm = Path(args[0]).with_name("riscv32-esp-elf-nm")
        rows = subprocess.check_output([nm, "-u", obj], text=True, timeout=10).splitlines()
        syms = sorted(row.split()[-1] for row in rows)
        permitted = {
            "esp_netif_get_handle_from_ifkey", "esp_netif_get_ip_info", "esp_netif_is_netif_up",
            "esp_netif_get_netif_impl_name", "esp_wifi_sta_get_ap_info", "httpd_start", "httpd_stop",
            "httpd_register_uri_handler", "httpd_resp_send", "httpd_resp_send_err",
            "httpd_resp_set_status", "httpd_resp_set_type", "httpd_req_get_hdr_value_len", "strcmp", "memset", "memcpy",
            "__stack_chk_fail", "__stack_chk_guard",
        }
        assert set(syms) <= permitted and {"httpd_start", "httpd_stop", "esp_wifi_sta_get_ap_info"} <= set(syms)
        for stub in ("esp_http_server.h", "esp_netif.h", "esp_wifi.h", "lwip/sockets.h"):
            f = folder / stub
            f.parent.mkdir(exist_ok=True)
            f.touch()
        binary = folder / "test_sta_static"
        subprocess.run(["/usr/bin/clang", "-std=c11", "-Wall", "-Wextra", "-Werror",
                        "-I", folder, CAND / "test_sta_static.c", "-o", binary], check=True, timeout=20)
        subprocess.run([binary], check=True, timeout=4)
        result = dict(compiler="ESP32-S31, pinned production SDK headers", undefined_symbols=syms,
                      host_sdk_fixture_passed=True,
                      page_sha256=PAGE_PIN, firmware_linked=False, device_requests=0,
                      listener_started=False, device_config_reads_or_writes=False)
        report.write_text(json.dumps(result, indent=2)+"\n")
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("new_report", type=Path)
    a = p.parse_args()
    if a.new_report.exists():
        p.error("new report path required")
    check(a.new_report)
