"""Cross-build storage, separate credential format and failure recovery. Synthetic input only."""
import argparse
import ctypes as C
from hashlib import sha256
import hmac
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

AT=Path(__file__).resolve().parent
SETUP=AT.with_name("local_onboarding_575")
MODEL=AT.with_name("model_no_selftest_587")

class Wifi(C.Structure):
    _fields_=[("ssid",C.c_char*33),("password",C.c_char*64)]

SIZE=C.sizeof(Wifi)
BOX=SIZE+12+16
CRYPT=C.CFUNCTYPE(C.c_bool,C.c_bool,C.POINTER(Wifi),C.POINTER(Wifi),C.c_void_p)
MOCK=r'''#include <stdio.h>
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <errno.h>
/* shim injects only storage errors; write only inside a disposable directory */
static unsigned failure,operations;
static ssize_t f_write(int fd,const void *p,size_t n) {
    operations++;
    return write(fd,p,failure==1 ? n-1:n);
}
static int f_sync(int fd) { return failure==2 ? -1:fsync(fd); }
static int f_rename(const char *a,const char *b) { return failure==3 ? -1:rename(a,b); }
#define write f_write
#define fsync f_sync
#define rename f_rename
#include "wifi_profile_605.inc"
#undef write
#undef fsync
#undef rename
typedef bool (*Seal)(bool,const l605_network *,l605_network *,uint8_t *);
static Seal call;
static bool ready;
static int l605_storage_ready(void) { return ready; }
static void l605_wipe(void *p,size_t n) { memset(p,0,n); }
static bool l605_crypt(bool s,const l605_network *a,l605_network *b,uint8_t *box) {
    return ready && call && call(s,a,b,box);
}
static l605_network session;
int boot(Seal crypto,bool has_key,unsigned fault) {
    l605_wipe(&session,sizeof session); call=crypto;ready=has_key;failure=fault;operations=0;
    return RUNNING_REV;
}
int load(l605_network *out) { return l605_load(out); }
bool commit(const l605_network *p) { return l605_save(p); }
unsigned writes(void) { return operations; }
'''
def mock_key(c):
    key=hmac.digest(c,b"loom/settings/wifi-sta/v1/key\0","sha256")
    aad=b"loom/settings/wifi-sta/v1/record\0"
    token=0
    @CRYPT
    def perform(seal,src,dst,frame):
        nonlocal token
        try:
            if seal:
                token+=1
                nonce=token.to_bytes(12,"big")  # Synthetic test nonce only.
                clear=C.string_at(src,SIZE)
                record=nonce+AESGCM(key).encrypt(nonce,clear,aad)
                assert len(record)==BOX
                C.memmove(frame,record,BOX)
            else:
                record=C.string_at(frame,BOX)
                open_bytes=AESGCM(key).decrypt(record[:12],record[12:],aad)
                C.memmove(dst,open_bytes,SIZE)
            return True
        except Exception:
            return False
    return perform

def run(out):
    with TemporaryDirectory(prefix="loom605-persistence-") as root:
        scratch=Path(root)
        record=scratch/"wifi-sta-v1"
        staged=scratch/"wifi-sta-v1.new"
        src=scratch/"wifi-test.c"
        src.write_text(MOCK)
        def load_rev(rev):
            binary=scratch/f"fw-reader-{rev}.dylib"
            subprocess.run(["/usr/bin/clang","-std=c11","-D_DARWIN_C_SOURCE","-Wall","-Wextra","-Werror",
                            f"-DRUNNING_REV={rev}",f'-DL605_STORE_PATH="{record}"',
                            "-I",AT,"-dynamiclib",src,"-o",binary],check=True,timeout=20)
            d=C.CDLL(str(binary))
            d.boot.argtypes=[CRYPT,C.c_bool,C.c_uint]
            d.load.argtypes=d.commit.argtypes=[C.POINTER(Wifi)]
            d.commit.restype=C.c_bool
            return d
        first, upgraded=load_rev(605),load_rev(606)
        p=Wifi(b"fixture-network",b"not-a-real-password-1")
        q=Wifi(b"other-fixture",b"not-a-real-password-2")
        w=Wifi()
        key=mock_key(bytes(32))
        alien=mock_key(b"mock-other-board".ljust(32,b"\x00"))
        assert first.boot(key,True,0)==605
        assert first.load(C.byref(w))==0 and not record.exists() and first.writes()==0
        assert first.commit(C.byref(p)) and first.writes()==1
        initial=record.read_bytes()
        assert len(initial)==BOX and p.ssid not in initial and p.password not in initial and not staged.exists()
        first.boot(key,True,0)
        assert first.load(C.byref(w))==1 and bytes(w)==bytes(p) and first.writes()==0
        assert upgraded.boot(key,True,0)==606 and upgraded.load(C.byref(w))==1 and bytes(w)==bytes(p)
        for d in (first,upgraded):
            assert d.writes()==0
            d.boot(key,False,0)
            assert d.load(C.byref(w))==-2 and not any(bytes(w)) and not d.commit(C.byref(q))
            assert record.read_bytes()==initial and d.writes()==0
            d.boot(alien,True,0)
            assert d.load(C.byref(w))==-1 and not any(bytes(w))
            for point in (1,2,3):
                d.boot(key,True,point)
                assert not d.commit(C.byref(q))
                assert record.read_bytes()==initial and not staged.exists()
            d.boot(key,True,0)
        staged.write_bytes(initial[:17])
        assert upgraded.load(C.byref(w))==1 and bytes(w)==bytes(p) and staged.exists()
        corrupted=bytearray(initial); corrupted[-1]^=1
        record.write_bytes(corrupted)
        assert upgraded.load(C.byref(w))==-1 and not any(bytes(w))
        assert record.read_bytes()==corrupted  # Read failure never changes a record.
        record.write_bytes(initial)
        assert upgraded.commit(C.byref(q)) and upgraded.load(C.byref(w))==1 and bytes(w)==bytes(q)
        assert q.ssid not in record.read_bytes() and q.password not in record.read_bytes()
        assert first.load(C.byref(w))==1 and bytes(w)==bytes(q)
        empty=Wifi(b"open-fixture",b"")
        assert upgraded.commit(C.byref(empty)) and first.load(C.byref(w))==1 and bytes(w)==bytes(empty)
        bad=Wifi(b"fixture",b"short")
        assert not first.commit(C.byref(bad)) and upgraded.load(C.byref(w))==1 and bytes(w)==bytes(empty)
    # Execute the exact existing model C format test, which compares complete
    # structs on reopen including provider, URL, model, effort, and the saved Key.
    from importlib.util import spec_from_file_location,module_from_spec
    spec=spec_from_file_location("loom605_existing_model_storage", MODEL/"test_storage_587.py")
    mod=module_from_spec(spec); spec.loader.exec_module(mod)
    model_report=out.with_name(out.stem+"-model.json")
    mod.check(model_report)
    result={"wifi_host_abi":SIZE,"wifi_record_bytes":BOX,"old_and_next_mock_build_read_each_other":True,
            "wifi_fixture_no_plaintext_on_disk":True,"wifi_unsupported_protection_refused":True,
            "wifi_corrupt_and_failed_writes_keep_previous":True,"wifi_fresh_boot_retains_record":True,
            "model_format_source_sha256":sha256((MODEL/"model_store_587.inc").read_bytes()).hexdigest(),
            "existing_full_model_record_passed":json.loads(model_report.read_text()),
            "future_physical_ota_tested":False,"device_io":0,"real_credentials":0}
    with out.open("x") as f:
        f.write(json.dumps(result,ensure_ascii=False,indent=2)+"\n")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("new_report",type=Path)
    run(p.parse_args().new_report.absolute())
