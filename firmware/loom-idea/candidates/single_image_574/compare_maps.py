"""Offline size and retained firmware link proof. Never reads devices."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import re

SECTIONS = (".flash.text",".flash.rodata",".iram0.text",".dram0.data")
PARTITION = 0x1f0000
INTEREST = {
    "liblvgl__lvgl.a","libgeorgik__lua.a","liblua_module_lvgl.a","libloom_system_assets.a",
    "libtfpsacrypto.a","libnet80211.a","libpp.a","liblwip.a","libesp_iris.a",
    "libwpa_supplicant.a","libesp_http_server.a","libesp_netif.a","libhttp_parser.a",
}
CONFIG_SYMBOLS = {
    "STA":"esp_wifi_init", "http":"loom_config_static_sta_ready", "USB trust":"l565_init",
    "firmware confirmation":"esp_ota_mark_app_valid_cancel_rollback",
    "stable buttons":"loom_stationary_press_569", "Launcher acceptance":"loom_launcher_accept_once",
}
MAP_ROW = re.compile(r"^\s*(0x[0-9a-f]+)\s+(0x[0-9a-f]+)\s+(\S+)$")
MEMORY_ROW = re.compile(r"^(\.\S+)\s+(0x[0-9a-f]+)\s+(0x[0-9a-f]+)")
LIB = re.compile(r"(?:^|/)(lib[-a-zA-Z0-9_]+\.a)\(")
MAP_SYMBOL = re.compile(r"^\s+0x[0-9a-f]+\s+(\w[.\w]+)\s*$")

def parse(path):
    data=path.read_bytes()
    arrays=data.decode().split("Linker script and memory map",1)[1]
    arrays=arrays.split(".flash.rodata_noload",1)[0]
    sec={}
    interest=Counter()
    names=set()
    kind=""
    for line in arrays.splitlines():
        row=MEMORY_ROW.match(line)
        if row:
            kind=row[1]
            if kind in SECTIONS:
                sec[kind]=int(row[3],16)
        elif kind in SECTIONS:
            row=MAP_ROW.match(line)
            if row:
                a=LIB.search(row[3])
                if a and a[1] in INTEREST:
                    interest[a[1]]+=int(row[2],16)
            sym=MAP_SYMBOL.match(line)
            if sym:
                names.add(sym[1])
    if set(sec)!=set(SECTIONS):
        raise ValueError("main image sections incomplete")
    return {"map_sha256":sha256(data).hexdigest(),"image_sections":sec,
            "matched_input_archive_bytes":dict(sorted(interest.items())),
            "map_named_symbols":{k:any(n==v or n.startswith(v+".") for n in names)
                                  for k,v in CONFIG_SYMBOLS.items()}}

def compare(maps):
    out={}
    for name,path,report in maps:
        item=parse(Path(path))
        doc=json.loads(Path(report).read_text())
        if name=="569":
            n=doc["app"]["bytes"]
        else:
            n=doc.get("sta_linked_bytes") or doc["main_app_bytes"]
        item.update(image_bytes=n, main_app_capacity=PARTITION, free=PARTITION-n)
        out[name]=item
    return out

if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("new_report",type=Path)
    p.add_argument("--measure",nargs=3,action="append",metavar=("NAME","LINK_MAP","IMAGE_REPORT"))
    a=p.parse_args()
    if not a.measure:
        p.error("one or more map/report tuples are needed")
    with a.new_report.open("x") as output:
        json.dump(compare(a.measure),output,ensure_ascii=False,indent=2)
        output.write("\n")
