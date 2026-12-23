"""Build a fixed gzip HTTP asset and a dormant route object for link sizing."""
import gzip
import json
from pathlib import Path
import shlex
import struct
import subprocess
from zlib import crc32
from hashlib import sha256

from solid_assets import deflate

CAND = Path(__file__).resolve().parent
REPO = CAND.parents[3]
ARCH = REPO / ("copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录/"
               "2026-12-18-ep04-config-570-local-preview")
PIN = "72cbec890e175cf6e0db1dfb58082aee3dc2c265613f0149ca7dee924bc68fb9"


def payload():
    raw = (ARCH / "index.html").read_bytes()
    if sha256(raw).hexdigest() != PIN:
        raise ValueError("fixed public resource changed")
    zip_data = b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x02\xff" + deflate(raw) + struct.pack("<II", crc32(raw), len(raw))
    if gzip.decompress(zip_data) != raw:
        raise ValueError("gzip public asset changed")
    return raw, zip_data


def replace_legacy_header(files):
    # For one disposable link only, late-bound HTTP uses the same complete
    # self-contained 570 public page rather than duplicating the 568 bundle.
    key = "main/main.c"
    old = b'#include "loom_config_preview_568.inc"\n'
    if files[key].count(old) != 1:
        raise ValueError("unexpected source order / prior resource missing")
    files[key] = files[key].replace(old, b'\n', 1)
    del files["main/loom_config_preview_568.inc"]


def append_route(argv, base, work):
    raw, packed = payload()
    generated = work / "compact-route"
    generated.mkdir()
    file = generated / "public_config_page_571.h"
    file.write_text("#define LOOM_CFG_PUBLIC_GZIP 1\nstatic const unsigned char loom_public_config_page[] = {\n"
                    + "\n".join("  "+", ".join(f"0x{x:02x}" for x in packed[i:i+20])+","
                                for i in range(0,len(packed),20))+"\n};\n")
    db = json.loads((base / "compile_commands.json").read_bytes())
    row, = [r for r in db if r["file"].endswith("/esp_http_server/src/httpd_main.c")]
    args = shlex.split(row["command"])
    if args[-4] != "-o" or args[-2:] != ["-c", row["file"]]:
        raise ValueError("unexpected HTTP SDK compile command")
    headers = set()
    for r in db:
        if r["file"].endswith(("/esp_netif/lwip/esp_netif_lwip.c", "/esp_wifi/src/wifi_init.c")):
            headers.update(x for x in shlex.split(r["command"]) if x.startswith("-I"))
    obj = generated / "sta_static.o"
    subprocess.run([*args[:-4], *sorted(headers), "-I"+str(generated), "-Oz", "-Werror",
                    "-o", obj, "-c", CAND / "sta_static.c"], cwd=row["directory"], check=True, timeout=25)
    replace_flags = ["-Wl,--undefined=loom_config_static_sta_ready", "-Wl,--undefined=loom_config_static_sta_lost"]
    begin = next(i for i,x in enumerate(argv) if x.endswith(".a"))
    (work / "ROUTE-RESOURCE.json").write_text(json.dumps(dict(
        methods=["GET","HEAD"], exact_route="/loom/config", response_encoding="gzip", bytes=len(packed),
        uncompressed_bytes=len(raw), content_sha256=PIN, linked_only=True, device_io=0),indent=2)+"\n")
    return argv[:begin] + [*replace_flags, str(obj)] + argv[begin:]
