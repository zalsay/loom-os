"""Exercise actual 587 file handling with host AEAD and synthetic input only."""
import argparse
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

AT=Path(__file__).resolve().parent
BASE=AT.with_name("local_onboarding_575")

def exact(s,a,b):
    if s.count(a)!=1: raise ValueError(f"unexpected pinned test fixture: {a!r}")
    return s.replace(a,b,1)

def check(report):
    with TemporaryDirectory(prefix="loom587-actual-storage-test-") as d:
        work=Path(d)
        for name in ("model_profile_575.inc","model_profile_575.h","index.html"):
            shutil.copyfile(BASE/name,work/name)
        shutil.copyfile(AT/"model_store_587.inc",work/"model_store_587.inc")
        s=(BASE/"test_store_575.c").read_text()
        s=exact(s,'static void *m575_private(size_t n) { return calloc(1,n); }',
                'static unsigned encrypt_calls, decrypt_calls;')
        s=exact(s,'    return available && backend && backend(write,in,out,box);',
                '    if(!available || !backend) return false;\n    if(write) ++encrypt_calls; else ++decrypt_calls;\n    return backend(write,in,out,box);')
        s=exact(s,'#include "model_store_575.inc"','#include "model_store_587.inc"')
        s=exact(s,'    backend=callback; available=key; point=fail_at; calls=0;',
                '    backend=callback; available=key; point=fail_at; calls=0; encrypt_calls=decrypt_calls=0;')
        s=exact(s,'bool capability(void) { return m575_probe_crypto(); }',
                'unsigned encrypted(void) { return encrypt_calls; }\nunsigned decrypted(void) { return decrypt_calls; }')
        (work/"test_store_575.c").write_text(s)
        p=(BASE/"test_575.py").read_text()
        p=exact(p,'        native.capability.restype=c.c_bool',
                  '        native.encrypted.restype=native.decrypted.restype=c.c_uint')
        p=exact(p,'''        assert native.mutations()==0 and not native.capability() and not f.exists()
        native.open_fixture(raw,True,0)
        assert native.capability() and native.mutations()==0 and not f.exists()
        assert native.get(c.byref(out))==0 and native.mutations()==0
        assert native.put(c.byref(p))''',
                  '''        assert native.mutations()==0 and native.encrypted()==native.decrypted()==0 and not f.exists()
        native.open_fixture(raw,True,0)
        assert native.get(c.byref(out))==0 and native.mutations()==0 and not f.exists()
        assert native.encrypted()==native.decrypted()==0
        assert native.put(c.byref(p)) and native.encrypted()==1 and native.decrypted()==0''')
        p=exact(p,'        assert native.get(c.byref(out))==1 and bytes(p)==bytes(out) and native.mutations()==0',
                  '''        assert native.get(c.byref(out))==1 and bytes(p)==bytes(out) and native.mutations()==0
        assert native.decrypted()==1 and native.encrypted()==0''')
        p=exact(p,'storage_read_only_on_view=True,synthetic_crypto_capability_probe_no_writes=True,storage_without_device_key_rejected=True,',
                  '''storage_read_only_on_view=True,empty_profile_calls_no_crypto=True,
                existing_record_decrypts_only_once=True,explicit_save_encrypts=True,
                standalone_selftest=False,storage_without_device_key_rejected=True,''')
        scope={"__file__":str(work/"test_575.py"),"__name__":"synthetic_587"}
        exec(compile(p, "<synthetic 587 host storage>", "exec"),scope)
        scope["check"](report)

if __name__=="__main__":
    p=argparse.ArgumentParser(); p.add_argument("report",type=Path)
    check(p.parse_args().report)
