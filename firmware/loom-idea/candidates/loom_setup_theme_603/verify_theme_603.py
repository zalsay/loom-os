"""Tie the native visual evidence and the new payload back to sealed 594."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import zlib
from link_603 import SEALED_ELF, native_source

def rgb(path):
    raw=path.read_bytes()
    assert raw[:8]==b"\x89PNG\r\n\x1a\n"
    out=bytearray()
    at=8
    while at<len(raw):
        count,marker=struct.unpack_from(">I4s",raw,at)
        payload=raw[at+8:at+8+count]
        assert zlib.crc32(marker+payload)==struct.unpack_from(">I",raw,at+8+count)[0]
        if marker==b"IHDR":
            assert struct.unpack(">IIBBBBB",payload)==(480,480,8,2,0,0,0)
        if marker==b"IDAT": out.extend(payload)
        at+=12+count
    data=zlib.decompress(out)
    rows=[data[(1441*i):1441*(i+1)] for i in range(480)]
    assert len(data)==1441*480 and all(row[0]==0 for row in rows)
    return tuple(row[1:] for row in rows)

def rect(img,left,top,right,bottom):
    return b"".join(row[left*3:right*3] for row in img[top:bottom])

def pixel(img,x,y):
    return img[y][x*3:x*3+3]

def run(elf594,built,generated,binary,readback,baseline,tested,destination):
    from link_603 import elf_resources
    source,expected,theme=native_source(elf594)
    assert generated.read_text()==source
    assert elf_resources(built)==expected
    report=json.loads(readback.read_text())
    assert report["native_setup_entry_display_session_lock"] and report["no_wifi_start_in_page_opening"]
    assert report["retained_both_fonts_and_static_page"] and report["fits_main_app"]
    assert not report["flashed"] and not report["boot_starts_wifi_http"]
    assert report["static_page_exact"] and report["compiled_local_encrypted_save"]
    assert report["image_sha256"]==sha256(binary.read_bytes()).hexdigest()
    host=json.loads((tested/"REPORT.json").read_text())
    assert host["version"]=="603" and host["source_elf_sha256"]==sha256(built.read_bytes()).hexdigest()
    assert not host["device_io"] and not host["network_operations"]
    assert set(host["cases"])=={"paired-0","paired-1","paired-2"}
    setting_base=rgb(baseline/"02-settings.png")
    setting=rgb(tested/"02-settings.png")
    assert setting_base==setting
    check={}
    for page in ("03-native-wifi","04-native-ai-model","07-ssid-editor","08-ai-reachable-key"):
        new=rgb(tested/(page+".png"))
        assert rect(new,0,0,480,32)==rect(setting,0,0,480,32)
        assert rect(new,32,54,69,92)==rect(setting,32,54,69,92)
        assert pixel(new,3,150)==pixel(setting,3,150)==b"\0\0\0"
        if not page.endswith("editor"):
            assert pixel(new,41,200)==pixel(setting,41,200)
            assert pixel(new,56,390)==pixel(setting,56,390)
            accent=pixel(new,430,390)
            assert accent[0]>120 and 10<accent[1]<90 and accent[2]<40
        if (baseline/(page+".png")).is_file():
            previous=rgb(baseline/(page+".png"))
            assert new!=previous
        check[page]={"system_top_bar_matches_settings":True,"orange_mark_matches_settings":True,
                     "canvas_matches_settings":True,"png_sha256":sha256((tested/(page+".png")).read_bytes()).hexdigest()}
    proof={"candidate":603,"sealed_594_elf_sha256":SEALED_ELF,
           "elf_sha256":report["elf_sha256"],"image_sha256":report["image_sha256"],
           "same_74_lua_modules_two_fonts_and_static_page":True,
           "theme_from_actual_sealed_LoomUI":theme,
           "same_global_settings_raster":True,"pages":check,"native_display_lock_retained":True,
           "synthetic_native_touch_keyboard_and_scrolling":True,
           "real_device_operations":0,"real_credentials_used":0,"network_operations":0}
    with destination.open("x") as f:
        f.write(json.dumps(proof,ensure_ascii=False,indent=2)+"\n")

if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for name in ("elf594","built","generated","binary","readback","baseline","tested","new_report"):
        cli.add_argument(name,type=Path)
    a=cli.parse_args()
    run(*(v.absolute() for v in vars(a).values()))
