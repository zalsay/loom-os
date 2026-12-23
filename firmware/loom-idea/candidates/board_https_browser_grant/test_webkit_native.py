"""Real isolated WebKit + loopback TLS + production C request and save routines."""
import ctypes as C
from hashlib import sha256
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import importlib.util
import json
from pathlib import Path
import ssl
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from cryptography.hazmat.primitives import serialization
from cryptography.x509.oid import ExtendedKeyUsageOID

AT=Path(__file__).resolve().parent
PRE=AT.with_name("board_https_model_config")
BASE=AT.with_name("local_onboarding_575")
STORE=AT.with_name("model_no_selftest_587")
ADAPTER=AT.with_name("browser_model_commit")
spec=importlib.util.spec_from_file_location("host_fixture_605",PRE/"test_https_config.py")
fx=importlib.util.module_from_spec(spec)
spec.loader.exec_module(fx)

COOKIE="__Host-LoomModelConfig"
TEST_BROWSER_TOKEN=bytes.fromhex("15"*32)
KEY=b"TEST-ONLY-native-browser-grant-mac"
MAC=C.CFUNCTYPE(C.c_bool,C.c_void_p,C.c_size_t,C.c_void_p)
GRANT_BYTES=68
TEST_MODELS_KEY=b"test-only-WebKit-fixture-key"
SUCCESS=1


@MAC
def mac(p,n,out):
    if not 0<n<=80: return False
    C.memmove(out,hmac.digest(KEY,C.string_at(p,n),sha256),32)
    return True


def record(token=None):
    # This fixture fabricates signed state on the host solely to exercise
    # authorized/revoked reads. No production issuer/installer is called.
    proof=hmac.digest(KEY,b"loom/model/config/cookie/v1\0"+token,sha256) if token else bytes(32)
    content=b"LM\x01"+bytes([bool(token)])+proof
    return content+hmac.digest(KEY,b"loom/model/config/record/v1\0"+content,sha256)


def native_fixture(work):
    wrapper=(BASE/"test_store_575.c").read_text()
    wrapper=wrapper.replace("model_store_575.inc","model_store_587.inc")
    wrapper=wrapper.replace("static void *m575_private(size_t n) { return calloc(1,n); }","")
    wrapper=wrapper.replace("bool capability(void) { return m575_probe_crypto(); }","")
    source=work/"native.c"
    source.write_text(wrapper+'''
#include "model_submit.inc"
#include "config_request.inc"
#include "model_browser_grant.inc"
#include "model_store_serial.inc"
#include "model_commit_serial.inc"
#include "grant_record_commit.inc"
static l618_grant session;
bool install_fixture(l618_mac_fn f,const uint8_t *source,size_t size) {
    return l618_load_authenticated(&session,f,source,size);
}
bool auth_fixture(const char *header,size_t size) {
    return l618_check_cookie(&session,header,size);
}
bool may_accept(bool tls,const char *p,const char *host,const char *loc,const char *origin,const char *t,const char *h,size_t n) {
    return loom_form_write_allowed(tls && auth_fixture(h,n),p,host,loc,origin,t);
}
int submit(char *p,size_t n) {
    int result=l618_serial_commit(p,n);
    m575_wipe(p,n);
    return result;
}
bool fixture_claim(void) { return l618_claim_model(); }
void fixture_release(void) { l618_release_model(); }
bool provision_fixture(l618_mac_fn f,const uint8_t *token,bool revoke,bool owner,bool stopped) {
    return l618_commit_record_for_local_owner(f,token,revoke,owner,stopped);
}
''')
    dyn=work/"device-fixture.dylib"
    state=work/"model-profile-v1"
    provision=work/"model-browser-grant-v1"
    subprocess.run(["/usr/bin/clang","-std=c11","-D_DARWIN_C_SOURCE","-Wall","-Wextra","-Werror","-O2",
                    "-dynamiclib","-I",AT,"-I",BASE,"-I",STORE,"-I",ADAPTER,"-I",PRE,
                    f'-DM575_FILE="{state}"',f'-DL618_GRANT_FILE="{provision}"',source,"-o",dyn],check=True,timeout=25)
    lib=C.CDLL(str(dyn))
    lib.open_fixture.argtypes=[fx.shared.Crypt,C.c_bool,C.c_int]
    lib.install_fixture.argtypes=[MAC,C.c_char_p,C.c_size_t]
    lib.install_fixture.restype=C.c_bool
    lib.auth_fixture.argtypes=[C.c_char_p,C.c_size_t]
    lib.auth_fixture.restype=C.c_bool
    lib.may_accept.argtypes=[C.c_bool,*[C.c_char_p]*6,C.c_size_t]
    lib.may_accept.restype=C.c_bool
    lib.submit.argtypes=[C.POINTER(C.c_char),C.c_size_t]
    lib.get.argtypes=[C.POINTER(fx.P)]
    lib.put.argtypes=[C.POINTER(fx.P)]
    lib.put.restype=C.c_bool
    lib.fixture_claim.restype=C.c_bool
    lib.provision_fixture.argtypes=[MAC,C.c_char_p,C.c_bool,C.c_bool,C.c_bool]
    lib.provision_fixture.restype=C.c_bool
    return lib,state,provision


def run(webkit,output):
    assert webkit.is_file()
    with TemporaryDirectory(prefix="loom-native-webkit-loopback-") as temp:
        p=Path(temp)
        lib,state,provision=native_fixture(p)
        storage_key=fx.shared.callback(bytes(32))
        lib.open_fixture(storage_key,True,0)
        cookie_header=COOKIE+"="+TEST_BROWSER_TOKEN.hex()
        cookie_bytes=cookie_header.encode()
        bad_record=bytes([0])*GRANT_BYTES
        verified=record(TEST_BROWSER_TOKEN)
        revoked=record()
        assert len(verified)==GRANT_BYTES
        assert not lib.auth_fixture(cookie_bytes,len(cookie_bytes))
        assert not lib.install_fixture(mac,bad_record,len(bad_record))
        assert not lib.install_fixture(mac,verified,len(verified)-1)
        assert not lib.auth_fixture(cookie_bytes,len(cookie_bytes))
        assert lib.install_fixture(mac,verified,len(verified))
        assert not lib.auth_fixture((cookie_header+"; "+cookie_header).encode(),2*len(cookie_bytes)+2)
        assert not lib.auth_fixture((cookie_header+" ").encode(),len(cookie_bytes)+1)
        assert lib.auth_fixture(cookie_bytes,len(cookie_bytes))
        assert lib.install_fixture(mac,revoked,len(revoked))
        assert not lib.auth_fixture(cookie_bytes,len(cookie_bytes))
        assert lib.install_fixture(mac,verified,len(verified))
        assert lib.auth_fixture(cookie_bytes,len(cookie_bytes))
        latest=fx.P(0,0,b"https://legacy.invalid",b"old-model",b"test-only-before")
        assert lib.put(C.byref(latest))
        prior=state.read_bytes()
        assert not lib.provision_fixture(mac,TEST_BROWSER_TOKEN,False,False,True)
        assert not lib.provision_fixture(mac,TEST_BROWSER_TOKEN,False,True,False)
        assert not provision.exists() and state.read_bytes()==prior
        assert lib.provision_fixture(mac,TEST_BROWSER_TOKEN,False,True,True)
        assert provision.read_bytes()==verified and TEST_BROWSER_TOKEN not in provision.read_bytes()
        assert lib.install_fixture(mac,provision.read_bytes(),GRANT_BYTES)
        assert lib.fixture_claim()
        held=C.create_string_buffer(b"p=0&e=0&m=o3&u=https%3A%2F%2Fmodels.invalid&r=1&k=test-only-blocked")
        try:
            assert lib.submit(held,len(held)-1)==4 and not any(held.raw)  # BUSY/UNAVAILABLE
            assert state.read_bytes()==prior
        finally:
            lib.fixture_release()
        keep={n:(p/n) for n in ("wifi-sta-v1","pairing-material","app-a","package-a")}
        for i,(n,f) in enumerate(keep.items()):
            f.write_bytes(bytes([i+1])*46)
        sibling_hash={n:sha256(f.read_bytes()).hexdigest() for n,f in keep.items()}

        root=fx.certificate(p,"loopback-device-test-root")
        server=fx.certificate(p,"loopback-device",root,ExtendedKeyUsageOID.SERVER_AUTH)
        trust_der=p/"fixture-anchor.der"
        trust_der.write_bytes(root[0].public_bytes(serialization.Encoding.DER))
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.minimum_version=ssl.TLSVersion.TLSv1_2
        tls.maximum_version=ssl.TLSVersion.TLSv1_2
        tls.load_cert_chain(server[2],server[3])
        assert tls.verify_mode==ssl.CERT_NONE  # Browser checks board, native grant checks browser.
        page=(PRE/"model_config.html").read_bytes()
        metrics={"form_post":0,"stored":0,"missing_grant":0,"fixture_issued":0}
        direct_post_checks=[]
        def field(x): return x.encode() if x is not None and x.isascii() else b""

        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def reply(self,c,body=b"",headers=()):
                assert self.connection.version()=="TLSv1.2"
                self.send_response(c)
                for name,value in headers: self.send_header(name,value)
                self.send_header("Content-Type","text/html; charset=utf-8")
                self.send_header("Cache-Control","no-store")
                self.send_header("X-Content-Type-Options","nosniff")
                self.send_header("Content-Security-Policy",
                                 "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
                self.send_header("Content-Length",str(len(body)))
                self.end_headers()
                if self.command!="HEAD": self.wfile.write(body)
            def do_GET(self):
                if self.path=="/fixture-enroll":
                    # Synthetic host fixture only; never part of the S31 route.
                    metrics["fixture_issued"]+=1
                    return self.reply(303,headers=(
                        ("Location","/loom/config"),
                        ("Set-Cookie",cookie_header+"; Path=/; Secure; HttpOnly; SameSite=Strict")))
                if self.path!="/loom/config" or self.headers.get("Host")!=identity:
                    return self.reply(404)
                c=field(self.headers.get("Cookie"))
                if not lib.auth_fixture(c,len(c)):
                    metrics["missing_grant"]+=1
                    return self.reply(403,b"Configuration access not granted")
                self.reply(200,page)
            do_HEAD=do_GET
            def do_POST(self):
                c=field(self.headers.get("Cookie"))
                if not lib.may_accept(isinstance(self.connection,ssl.SSLSocket),
                    field(self.path),field(identity),field(self.headers.get("Host")),
                    field(self.headers.get("Origin")),field(self.headers.get("Content-Type")),c,len(c)):
                    return self.reply(403,b"Save not authorized")
                try:
                    n=int(self.headers.get("Content-Length",""))
                except ValueError:
                    return self.reply(400)
                if not 1<=n<=1280: return self.reply(400)
                data=C.create_string_buffer(n)
                if self.rfile.readinto(data)!=n: return self.reply(400)
                metrics["form_post"]+=1
                result=lib.submit(data,n)
                assert not any(data.raw)
                if result in (SUCCESS,2):
                    metrics["stored"]+=1
                    return self.reply(200,b"Saved.")
                self.reply(422,b"Could not save.")

        server_loop=HTTPServer(("127.0.0.1",0),Handler)
        identity=f"127.0.0.1:{server_loop.server_port}"
        server_loop.socket=tls.wrap_socket(server_loop.socket,server_side=True)
        thread=Thread(target=server_loop.serve_forever,daemon=True)
        thread.start()
        def browser(state):
            call=subprocess.run([webkit,"https://"+identity,state,trust_der],
                                text=True,capture_output=True,timeout=15)
            if call.returncode:
                raise RuntimeError(f"WebKit {state}: {call.stdout.strip()} {call.stderr.strip()}")
            return call.stdout.strip()
        outcomes={}
        try:
            for label,req in (
                ("plaintext",dict(tls=False)),
                ("offsite",dict(origin=b"https://elsewhere.invalid")),
                ("unknown-cookie",dict(c=b"wrong")),
                ("foreign-path",dict(path=b"/install")),
            ):
                args=dict(tls=True,path=b"/loom/config",host=field(identity),loc=field(identity),
                          origin=field("https://"+identity),typ=b"application/x-www-form-urlencoded",c=cookie_bytes)
                args.update(req)
                assert not lib.may_accept(*args.values(),len(args["c"])),label
                direct_post_checks.append(label)
            for mode in ("untrusted","no-grant"):
                outcomes[mode]=browser(mode)
                assert state.read_bytes()==prior and metrics["form_post"]==0
            outcomes["save"]=browser("save")
            out=fx.P()
            assert lib.get(C.byref(out))==1 and out.model==b"o3" and out.effort==2 and out.key==TEST_MODELS_KEY
            assert TEST_MODELS_KEY not in state.read_bytes()
            assert lib.install_fixture(mac,verified,len(verified))  # reload same current record
            outcomes["keep"]=browser("keep")
            assert lib.get(C.byref(out))==1 and out.model==b"o3-mini" and out.effort==3 and out.key==TEST_MODELS_KEY
            kept=state.read_bytes()
            assert lib.provision_fixture(mac,None,True,True,True)
            assert provision.read_bytes()==revoked
            assert lib.install_fixture(mac,provision.read_bytes(),GRANT_BYTES)
            outcomes["revoked"]=browser("revoked")
            assert metrics["stored"]==2 and state.read_bytes()==kept
            assert all(sha256(f.read_bytes()).hexdigest()==sibling_hash[n] for n,f in keep.items())
        finally:
            server_loop.shutdown()
            server_loop.server_close()
            thread.join(3)
    result=dict(result="PASS",automated_real_browser="isolated macOS WebKit",tls="standard server-auth TLS 1.2",
        cookie_secure_http_only_site_local=True, native_grant_parsing_and_record_hmac=True,
        productive_storage_code=True, shared_model_storage_lock_preserves_old_record_when_busy=True,
        isolated_grant_record_installed_and_revoked_on_host=True,
        provisioning_without_local_approval_and_while_verifier_running_refused=True,
        browser_outcomes=outcomes,native_negative_scope_cases=direct_post_checks,
        existing_model_readback_preserved=True, sibling_profile_and_app_fixtures_unchanged=True,
        no_actual_device_certificate_or_user_trust_change=True,hardware_io=0,external_requests=0,firmware_writes=0)
    with output.open("x") as dest:
        print(json.dumps(result,indent=2),file=dest)
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    run(Path(sys.argv[1]).absolute(),Path(sys.argv[2]))
