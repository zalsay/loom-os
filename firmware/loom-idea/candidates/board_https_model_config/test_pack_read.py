"""Test the dormant external SYSTEM compressed byte reader; temporary files only."""
from hashlib import sha256
import ctypes
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zlib

from pack_overlay import AT,PIN
BODY=r'''
#define LOOM_PACK_HOST 1
#include <CommonCrypto/CommonDigest.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <fcntl.h>
static bool refuse_alloc;
#define LOOM_SYSTEM_COMPRESSED_BYTES 69937u
static const unsigned char loom_pack_sha[32]={SEAL};
static unsigned char *loom_571_alloc(size_t n) { return refuse_alloc ? NULL : malloc(n); }
static int loom_pack_open(void) { return open(ONLY_FIXTURE,O_RDONLY|O_NONBLOCK|O_NOFOLLOW); }
static bool loom_system_sha256(const unsigned char *p,size_t n,unsigned char out[32]) {
    return CC_SHA256(p,(CC_LONG)n,out)==out;
}
#include "immutable_pack_read.inc"
size_t checked(void *out,bool fail_alloc) {
    refuse_alloc=fail_alloc;
    unsigned char *p=loom_pack_load();
    if(!p) return 0;
    memcpy(out,p,LOOM_SYSTEM_COMPRESSED_BYTES);
    free(p);
    return LOOM_SYSTEM_COMPRESSED_BYTES;
}
'''


def verify(pack,output):
    data=pack.read_bytes()
    exact=sha256(data)
    assert len(data)==69937 and exact.hexdigest()==PIN
    physical_sha=sha256(zlib.decompress(data,-15)).hexdigest()
    with tempfile.TemporaryDirectory(prefix="loom-read-resource-") as work:
        work=Path(work)
        src=work/"fixture.c"; lib=work/"fixture.dylib"; fixture=work/"pinned-fixture"
        src.write_text(BODY.replace("SEAL",",".join(str(b) for b in exact.digest()))
                       .replace("ONLY_FIXTURE",json.dumps(str(fixture))))
        subprocess.run(["/usr/bin/clang","-std=c11","-D_DARWIN_C_SOURCE","-O2","-Werror",
                        "-Wall","-Wextra","-dynamiclib","-I",AT,src,"-o",lib],check=True,timeout=20)
        f=ctypes.CDLL(str(lib)).checked
        f.argtypes=[ctypes.c_void_p,ctypes.c_bool]
        f.restype=ctypes.c_size_t
        out=ctypes.create_string_buffer(len(data))
        assert f(out,False)==0 and not fixture.exists()
        fixture.write_bytes(data)
        assert f(out,True)==0 and fixture.read_bytes()==data
        assert f(out,False)==len(data) and out.raw==data
        assert sha256(zlib.decompress(out.raw,-15)).hexdigest()==physical_sha
        for bad in (data[:-1],data+b"\x00",bytes([data[0]^1])+data[1:]):
            fixture.write_bytes(bad)
            assert f(out,False)==0 and fixture.read_bytes()==bad
        fixture.unlink()
        other=work/"other"
        other.write_bytes(data)
        fixture.symlink_to(other)
        assert f(out,False)==0 and fixture.is_symlink()
    report=dict(result="PASS",input_bytes=len(data),compressed_sha256=PIN,decoded_sha256=physical_sha,
        accepted_byte_exact_payload=True,missing_short_oversized_corrupt_symlink_rejected=True,
        allocation_failure_rejected=True,device_io=0,staged_on_device=False)
    with output.open("x") as f:
        print(json.dumps(report,indent=2),file=f)
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    verify(Path(sys.argv[1]),Path(sys.argv[2]))
