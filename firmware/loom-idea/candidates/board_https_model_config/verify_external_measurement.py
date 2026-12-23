"""Read back an offline sizing ELF. Never generates or flashes an image."""
import argparse
import base64
from hashlib import sha256
import io
import json
from pathlib import Path
import struct
import zlib
from elftools.elf.elffile import ELFFile

from pack_overlay import AT, PIN


def read_artifact(path,raw):
    data=path.read_bytes()
    elf=ELFFile(io.BytesIO(data))
    assert elf.elfclass==32 and elf.header["e_machine"]=="EM_RISCV"
    symbols=elf.get_section_by_name(".symtab")
    flash=elf.get_section_by_name(".flash.rodata")
    sections={s.name:s for s in elf.iter_sections()}
    selected={"httpd_ssl_start","httpd_ssl_stop","mbedtls_ssl_handshake","esp_tls_server_session_create",
              "loom_https_start","loom_https_on_request","loom_form_submit","loom_571_asset_bytes",
              "l616_page_capacity","l616_route_capacity"}
    def records(name):
        return [s for s in symbols.get_symbol_by_name(name) or [] if s["st_shndx"]!="SHN_UNDEF"]
    def read(name):
        rows=[]
        for s in records(name):
            section=elf.get_section(s["st_shndx"])
            offset=s["st_value"]-section["sh_addr"]
            size=s["st_size"]
            assert 0<=offset<=section["sh_size"]-size
            rows.append(section.data()[offset:offset+size])
        return rows
    table,=read("loom_system_asset_records")
    digest,=read("loom_system_whole_sha")
    assert sha256(raw).digest()==digest
    arr=flash.data()
    checked={}
    last=0
    for addr,offset,n,expected in struct.iter_unpack("<III32s",table):
        string=addr-flash["sh_addr"]
        assert 0<=string<len(arr) and offset==last and 0<n<=len(raw)-offset
        name=arr[string:arr.index(0,string)].decode()
        assert name not in checked and sha256(raw[offset:offset+n]).digest()==expected
        checked[name]=expected.hex()
        last=offset+n
    assert len(checked)==74 and last==len(raw)
    return dict(checked=checked,embedded_pack=read("loom_system_deflate"),
                fonts=[sha256(x).hexdigest() for x in read("loom_571_font_deflate")],
                original_page=[sha256(x).hexdigest() for x in read("loom_public_config_page")],
                html_page=read("l616_page_capacity"),actually_defined=sorted(s for s in selected if records(s)),
                sections={k:v["sh_size"] for k,v in sections.items() if k in {".flash.text",".flash.rodata"}},
                strings=arr,sha256=sha256(data).hexdigest())


def assess(baseline,embedded,external,packed,embedded_budget,external_budget,out):
    body=packed.read_bytes()
    assert len(body)==69937 and sha256(body).hexdigest()==PIN
    raw=zlib.decompress(body,-15)
    base=read_artifact(baseline,raw)
    assert base["sha256"]=="f7c8a805b98a898a002b68aa6be7e8289f756ffda92e3bebb5a97a0d6e3816cf"
    m=read_artifact(embedded,raw)
    ex=read_artifact(external,raw)
    assert base["checked"]==m["checked"]==ex["checked"]
    assert base["embedded_pack"]==m["embedded_pack"]==[body] and ex["embedded_pack"]==[]
    assert base["fonts"]==m["fonts"]==ex["fonts"]
    assert base["original_page"]==m["original_page"]==ex["original_page"]
    assert ex["html_page"]==[(AT/"model_config.html").read_bytes()]
    assert set(m["actually_defined"])<=set(ex["actually_defined"])
    assert {"loom_https_start","loom_https_on_request","loom_form_submit","l616_route_capacity",
            "httpd_ssl_start","esp_tls_server_session_create"}<=set(ex["actually_defined"])
    path=b"/nand/loom-os/system-bundles/system-"+base64.b32encode(bytes.fromhex(PIN)).rstrip(b"=").lower()+b".bin"
    assert path in ex["strings"]
    e=json.loads(embedded_budget.read_bytes()); x=json.loads(external_budget.read_bytes())
    cap=e["main_app_capacity"]; assert cap==x["main_app_capacity"]==2031616
    oversized=e["sta_linked_bytes"]
    without=x["sta_linked_bytes"]
    receipt=dict(
        baseline_main_app_bytes=2029376, min_embedded_tls_main_app_bytes=oversized,
        external_readonly_pack_plus_dormant_form_size_bytes=without, main_app_capacity_bytes=cap,
        external_variant_remaining_bytes=cap-without, resource_count_and_contents_preserved=74,
        old_readonly_page_and_embedded_fonts_unchanged=True, immutable_605_payload_sha256=PIN,
        html_source_exact_match=True, external_loader_path_exact=True,
        external_defined_symbols=ex["actually_defined"], base_readonly_sections=base["sections"],
        embedded_tls_sections=m["sections"], external_tls_sections=ex["sections"],
        external_elf_sha256=ex["sha256"], final_date_enabled_sdk_linked=False,
        provisioning_and_worker_connected=False, vendor_resource_staging_authorized=False,
        ready_to_flash=False, device_io=0,
    )
    with out.open("x") as f:
        print(json.dumps(receipt,indent=2),file=f)
    print(json.dumps(receipt,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for field in ("verified_605_elf","embedded_probe","external_probe","sealed_pack",
                  "embedded_budget","external_budget","new_report"):
        p.add_argument(field,type=Path)
    assess(*vars(p.parse_args()).values())
