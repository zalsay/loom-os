"""Offline tests: synthetic AEAD records and no raw data in the public page."""
import argparse
import ctypes as c
import hashlib
import hmac
from html.parser import HTMLParser
import json
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

CAND=Path(__file__).resolve().parent

class Profile(c.Structure):
    _fields_=[("provider",c.c_uint8),("effort",c.c_uint8),("endpoint",c.c_char*129),
              ("model",c.c_char*65),("key",c.c_char*193)]
SIZE=c.sizeof(Profile)
BOX=SIZE+28
Crypt=c.CFUNCTYPE(c.c_bool,c.c_bool,c.POINTER(Profile),c.POINTER(Profile),c.c_void_p)
AAD=b"loom/settings/model/v1/record\0"

def callback(raw_device):
    # Test-only key material, no real credentials or network.
    k=hmac.digest(raw_device,b"loom/settings/model/v1/key\0","sha256")
    @Crypt
    def fn(seal,a,b,dst):
        try:
            if seal:
                clear=c.string_at(a,SIZE)
                nonce=hmac.digest(raw_device,b"loom/model/v1/nonce".ljust(24,b"\0")+clear,
                                  "sha256")[:12]
                box=nonce+AESGCM(k).encrypt(nonce,clear,AAD)
                assert len(box)==BOX
                c.memmove(dst,box,BOX)
            else:
                box=c.string_at(dst,BOX)
                clear=AESGCM(k).decrypt(box[:12],box[12:],AAD)
                assert len(clear)==SIZE
                c.memmove(b,clear,SIZE)
            return True
        except Exception:
            return False
    return fn

class Passive(HTMLParser):
    def handle_starttag(self,name,attrs):
        assert name not in {"form","script","input","iframe","frame","textarea","button","link","img","embed"}
        assert not any(k.startswith("on") for k,v in attrs)

def check(output):
    with TemporaryDirectory(prefix="loom575-test-synthetic-") as tmp:
        scratch=Path(tmp)
        f=scratch/"model-fixture-record"
        staging=f.with_name(f.name+".new")
        dylib=scratch/"test.dylib"
        run(["/usr/bin/clang","-std=c11","-D_DARWIN_C_SOURCE","-Wall","-Wextra","-Werror",
             "-dynamiclib",f'-DM575_FILE="{f}"',CAND/"test_store_575.c","-o",dylib],
            timeout=20,check=True)
        native=c.CDLL(str(dylib))
        native.open_fixture.argtypes=[Crypt,c.c_bool,c.c_int]
        native.put.argtypes=[c.POINTER(Profile)]
        native.put.restype=c.c_bool
        native.capability.restype=c.c_bool
        native.get.argtypes=[c.POINTER(Profile)]
        native.get.restype=c.c_int
        native.m575_key_mask.argtypes=[c.c_char_p,c.c_char_p]
        native.m575_profile_valid.argtypes=[c.POINTER(Profile)]
        native.m575_profile_valid.restype=c.c_bool
        raw=callback(bytes(32)); other=callback(b"test-only-other-device".ljust(32,b"\x00"))
        p=Profile(0,3,b"https://provider.invalid/v1",b"o3",b"XxTESTONLY-Apikey-Zy")
        q=Profile(0,1,b"https://other.invalid/v1",b"o3-mini",b"KkTESTONLY-replacement-Tt")
        out=Profile()
        mask=c.create_string_buffer(13)
        native.m575_key_mask(p.key,mask)
        assert mask.value==b"Xx********Zy" and p.key not in mask.raw
        native.m575_key_mask(b"short-key",mask)
        assert mask.value==b"********"
        native.m575_key_mask(b"",mask)
        assert not mask.value
        native.open_fixture(raw,False,0)
        assert native.get(c.byref(out))==-2 and not native.put(c.byref(p)) and not f.exists()
        assert native.mutations()==0 and not native.capability() and not f.exists()
        native.open_fixture(raw,True,0)
        assert native.capability() and native.mutations()==0 and not f.exists()
        assert native.get(c.byref(out))==0 and native.mutations()==0
        assert native.put(c.byref(p))
        old=f.read_bytes()
        assert len(old)==BOX and not staging.exists()
        for value in (p.endpoint,p.model,p.key):
            if len(value)>8: assert value not in old
        native.open_fixture(raw,True,0)
        assert native.get(c.byref(out))==1 and bytes(p)==bytes(out) and native.mutations()==0
        native.open_fixture(other,True,0)
        assert native.get(c.byref(out))==-1 and not any(bytes(out))
        for offset in (0,12,len(old)-1):
            altered=bytearray(old); altered[offset]^=1
            f.write_bytes(altered)
            native.open_fixture(raw,True,0)
            assert native.get(c.byref(out))==-1 and not any(bytes(out))
        for wrong in (old[:-1],old+b"\0"):
            f.write_bytes(wrong)
            assert native.get(c.byref(out))==-1 and not any(bytes(out))
        f.write_bytes(old)
        for point in (1,2,3):
            native.open_fixture(raw,True,point)
            assert not native.put(c.byref(q))
            assert f.read_bytes()==old and not staging.exists()
        staging.write_bytes(old[:17])
        assert native.get(c.byref(out))==1 and bytes(out)==bytes(p)
        native.open_fixture(raw,True,0)
        assert native.put(c.byref(q)) and not staging.exists()
        assert f.read_bytes()!=old and native.get(c.byref(out))==1 and bytes(q)==bytes(out)
        assert q.key not in f.read_bytes()
        q.effort=2; q.provider=1
        assert not native.m575_profile_valid(c.byref(q))
        q.effort=0
        assert native.m575_profile_valid(c.byref(q))
        for bad in (b"http://provider.invalid",b"https://user@provider.invalid",b"https://site.invalid/?x=1",
                    b"https://provider/path.xml",b"https://provider.invalid/v1//foo"):
            q.endpoint=bad
            assert not native.m575_profile_valid(c.byref(q))
        q.endpoint=b"https://provider.invalid/v1"
        q.key=mask.value=b"Xx********Zy"
        assert not native.put(c.byref(q))
        parser=Passive()
        parser.feed((CAND/"index.html").read_text())
        assert not any(secret in (CAND/"index.html").read_bytes() for secret in (p.key,b"Xx********Zy"))
    result=dict(mask_short_only_stars=True,mask_long_two_each=True,mask_cannot_be_saved=True,
                storage_read_only_on_view=True,synthetic_crypto_capability_probe_no_writes=True,storage_without_device_key_rejected=True,
                host_crypto="AES-GCM and HMAC-SHA256 with synthetic key, same envelope and AAD",
                cross_device_and_bad_tag_rejected=True,truncated_data_oversize_rejected=True,
                failed_short_write_sync_and_rename_kept_previous=True,old_value_kept_with_leftover_temp=True,
                replacement_survives_reopen=True,reasoning_constrained_to_supported_models=True,
                public_page_has_no_live_fields_or_scripts=True,real_keys=0,requests=0,device_flash=0)
    with output.open("x") as fd: json.dump(result,fd,indent=2); fd.write("\n")
    print(json.dumps(result,indent=2))

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("new_report",type=Path)
    check(p.parse_args().new_report)
