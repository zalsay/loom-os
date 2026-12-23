"""Disposable flash-size overlay. Never installs or writes a NAND package."""
import base64
from hashlib import sha256
from pathlib import Path
import re

AT=Path(__file__).resolve().parent
PACK_HEADER="loom_system_assets_generated.h"
CACHE="loom_571_cache.inc"
PIN="f2b74415ccd49f2e8c2669a8892c0165386fe12afb8c56d0adee82cda56ba673"


def patch_provider(directory,baseline_pack):
    packed=baseline_pack.read_bytes()
    if sha256(packed).hexdigest()!=PIN: raise ValueError("605 resource digest mismatch")
    header=(directory/PACK_HEADER).read_text()
    matcher=r"static const unsigned char loom_system_deflate\[\] = \{(.*?)\n\};"
    entries=list(re.finditer(matcher,header,re.S))
    if len(entries)!=1 or len(packed)!=69937: raise ValueError("wrong frozen 605 stream")
    match=entries[0]
    image=bytes(int(x,16) for x in re.findall(r"0x([0-9a-f]{2})",match.group(1)))
    if image!=packed: raise ValueError("expected exact sealed 605 payload before externalizing")
    digest=sha256(packed).digest()
    filename="system-"+base64.b32encode(digest).decode().rstrip("=").lower()+".bin"
    if len(filename)!=63: raise ValueError("unexpected LittleFS basename")
    pins=[f'#define LOOM_PACK_FILE "/nand/loom-os/system-bundles/{filename}"',
          'static const unsigned char loom_pack_sha[32]={'+",".join(str(v) for v in digest)+'};']
    (directory/PACK_HEADER).write_text(header[:match.start()]+"\n".join(pins)+header[match.end():])
    f=directory/CACHE
    text=f.read_text()
    before='''            size_t n = loom_571_inflate(piece, LOOM_SYSTEM_UNCOMPRESSED_BYTES,
                                         loom_system_deflate, sizeof(loom_system_deflate));'''
    after='''            unsigned char *packed = loom_pack_load();
            size_t n = packed ? loom_571_inflate(piece, LOOM_SYSTEM_UNCOMPRESSED_BYTES,
                                     packed, LOOM_SYSTEM_COMPRESSED_BYTES) : 0;
            free(packed);'''
    if text.count(before)!=1: raise ValueError("expected original decoder seam")
    f.write_text('#include "immutable_pack_read.inc"\n'+text.replace(before,after,1))
    (directory/'immutable_pack_read.inc').write_bytes((AT/'immutable_pack_read.inc').read_bytes())
