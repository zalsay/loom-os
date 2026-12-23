"""605 native model persistence via a prospective browser commit, offline only."""
import ctypes as C
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

AT = Path(__file__).resolve().parent
BASE = AT.with_name("local_onboarding_575")
STORE = AT.with_name("model_no_selftest_587") / "model_store_587.inc"
spec = importlib.util.spec_from_file_location("host_model_fixture", BASE / "test_575.py")
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
P = fixture.Profile
P_PTR = C.POINTER(P)
INVALID, SAVED, UNCHANGED, NEED_KEY, UNAVAILABLE, READ_FAILED, WRITE_FAILED = range(7)


def check(artifact):
    with tempfile.TemporaryDirectory(prefix="loom-browser-model-submit-") as td:
        tmp = Path(td)
        record = tmp / "model-profile-v1"
        source = tmp / "fixture.c"
        wrapper = (BASE / "test_store_575.c").read_text()
        wrapper = wrapper.replace("model_store_575.inc", STORE.name)
        wrapper = wrapper.replace(
            "static void *m575_private(size_t n) { return calloc(1,n); }", ""
        ).replace("bool capability(void) { return m575_probe_crypto(); }", "")
        source.write_text(wrapper + '''
#include "model_submit.inc"
int submit(const m575_profile_t *input,bool replace) { return l616_model_submit(input,replace); }
''')
        binary = tmp / "model-fixture.dylib"
        subprocess.run(["/usr/bin/clang","-std=c11","-D_DARWIN_C_SOURCE","-O2","-Werror",
                        "-Wall","-Wextra","-dynamiclib",f'-DM575_FILE="{record}"',
                        "-I",BASE,"-I",AT,"-I",STORE.parent,source,"-o",binary],
                       check=True, timeout=20)
        native = C.CDLL(str(binary))
        native.open_fixture.argtypes = [fixture.Crypt,C.c_bool,C.c_int]
        native.submit.argtypes = [P_PTR,C.c_bool]
        native.submit.restype = C.c_int
        native.get.argtypes = [P_PTR]
        native.put.argtypes = [P_PTR]
        native.put.restype = C.c_bool
        raw = fixture.callback(bytes(32))
        valid = P(0,3,b"https://models.invalid/v1",b"o3",b"TEST-ONLY-ORIGINAL")
        keep = P(0,3,b"https://models.invalid/v1",b"o3",b"")
        kept_update = P(0,1,b"https://models.invalid/v1",b"o3-mini",b"")
        changed_endpoint = P(0,1,b"https://other.invalid/v1",b"o3-mini",b"")
        changed_provider = P(1,0,valid.endpoint,b"example-model",b"")
        replacements = P(1,0,b"https://other.invalid/v1",b"example-model",b"TEST-ONLY-REPLACEMENT")
        buf = P()
        def boot(available=True, fault=0):
            native.open_fixture(raw,available,fault)
        cases = []
        def expect(name, result, expected, writes=None):
            assert result == expected, name
            if writes is not None:
                assert native.mutations() == writes, name
            cases.append(name)
        boot()
        expect("missing input",native.submit(None,False),INVALID,0)
        expect("first save needs a new key",native.submit(C.byref(keep),False),NEED_KEY,0)
        assert not record.exists()
        expect("keep cannot include a key",native.submit(C.byref(valid),False),INVALID,0)
        expect("replace must include a key",native.submit(C.byref(keep),True),INVALID,0)
        boot(False)
        expect("no software fallback",native.submit(C.byref(valid),True),UNAVAILABLE,0)
        assert not record.exists()
        boot()
        for field,value in (
            ("key",b"Xx********Zz"),("key",b"K"*193),
            ("endpoint",b"http://models.invalid"),("endpoint",b"https://user@models.invalid"),
            ("endpoint",b"https://models.invalid/?encoded=none"),("endpoint",b"U"*129),
            ("model",b"with spaces"),("model",b"M"*65),("effort",255),("provider",255),
        ):
            check_profile=P.from_buffer_copy(bytes(valid))
            setattr(check_profile,field,value)
            expect(f"native validation field {field} #{len(cases)}",
                   native.submit(C.byref(check_profile),True),INVALID,0)
        invalid_effort=P.from_buffer_copy(bytes(changed_provider))
        invalid_effort.effort=3
        expect("unsupported provider reasoning",native.submit(C.byref(invalid_effort),False),INVALID,0)
        trailing=P.from_buffer_copy(bytes(keep))
        C.memmove(C.addressof(trailing)+P.key.offset+4,b"K",1)
        expect("no hidden byte in keep field",native.submit(C.byref(trailing),False),INVALID,0)
        # Seed a record through the existing on-device Settings save path.
        assert native.put(C.byref(valid))
        prior=record.read_bytes()
        assert valid.key not in prior
        boot()
        expect("unchanged keep is read-only",native.submit(C.byref(keep),False),UNCHANGED,0)
        assert record.read_bytes() == prior
        expect("changed endpoint requires new key",native.submit(C.byref(changed_endpoint),False),NEED_KEY,0)
        expect("changed provider requires new key",native.submit(C.byref(changed_provider),False),NEED_KEY,0)
        expect("update model/effort without exporting key",
               native.submit(C.byref(kept_update),False),SAVED,3)
        boot()
        assert native.get(C.byref(buf))==1 and buf.key==valid.key
        assert buf.model==kept_update.model and buf.effort==kept_update.effort
        prior=record.read_bytes()
        for fault,name in [(1,"short write"),(2,"failed sync"),(3,"failed rename")]:
            boot(fault=fault)
            expect(name,native.submit(C.byref(replacements),True),WRITE_FAILED)
            assert record.read_bytes()==prior and not record.with_suffix(".new").exists()
        record.write_bytes(prior[:-1])
        boot()
        expect("damaged record not changed on keep",native.submit(C.byref(keep),False),READ_FAILED,0)
        assert record.read_bytes()==prior[:-1]
        record.write_bytes(prior)
        expect("explicit new key and destination",native.submit(C.byref(replacements),True),SAVED,3)
        boot()
        assert native.get(C.byref(buf))==1 and bytes(buf)==bytes(replacements)
        assert replacements.key not in record.read_bytes()
        cases.append("reopened through existing Settings reader")
    summary=dict(
        outcome="pass", scenarios=len(cases), cases=cases,
        model_store="byte-for-byte 605 compatible native backend with synthetic host AEAD",
        model_store_sha256=hashlib.sha256(STORE.read_bytes()).hexdigest(),
        output="status enum only", route_registered=False, transport_enabled=False,
        real_credentials_used=0, network_requests=0, hardware_accesses=0, firmware_writes=0,
    )
    with artifact.open("x") as out:
        print(json.dumps(summary,indent=2),file=out)
    print(json.dumps(summary,indent=2))


if __name__=="__main__":
    check(Path(sys.argv[1]))
