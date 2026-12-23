"""Loopback-only mTLS integration with packaged form and actual native commit."""
import ctypes as C
import datetime as DT
import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer
import importlib.util
import json
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
from threading import Thread
from urllib.parse import urlencode

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization as SER
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
import ipaddress

AT=Path(__file__).resolve().parent
BASE=AT.with_name("local_onboarding_575")
ADAPTER=AT.with_name("browser_model_commit")
STORE=AT.with_name("model_no_selftest_587")
spec=importlib.util.spec_from_file_location("native_storage_fixture",BASE/"test_575.py")
shared=importlib.util.module_from_spec(spec)
spec.loader.exec_module(shared)
P=shared.Profile
TEST_KEY=b"TEST-ONLY-http-form%+=/safe"
TEST_KEY_2=b"TEST-ONLY-http-form-next"
ROUTE="/loom/config"
FORM="application/x-www-form-urlencoded"


def compile_native(work):
    src=work/"fixture.c"
    wrapper=(BASE/"test_store_575.c").read_text()
    wrapper=wrapper.replace("model_store_575.inc","model_store_587.inc")
    wrapper=wrapper.replace("static void *m575_private(size_t n) { return calloc(1,n); }","")
    wrapper=wrapper.replace("bool capability(void) { return m575_probe_crypto(); }","")
    src.write_text(wrapper+'''
#include "model_submit.inc"
#include "config_request.inc"
bool allow_form(bool client,const char *path,const char *identity,const char *host,const char *origin,const char *content) {
    return loom_form_write_allowed(client,path,identity,host,origin,content);
}
int submit(char *body,size_t size) {
    int r=loom_form_submit(body,size);
    m575_wipe(body,size);
    return r;
}
''')
    dylib=work/"commit.dylib"
    record=work/"model-profile-v1"
    subprocess.run(["/usr/bin/clang","-std=c11","-D_DARWIN_C_SOURCE","-O2","-Werror","-Wall",
                    "-Wextra","-dynamiclib",f'-DM575_FILE="{record}"',"-I",BASE,"-I",STORE,
                    "-I",ADAPTER,"-I",AT,src,"-o",dylib],check=True,timeout=20)
    native=C.CDLL(str(dylib))
    native.open_fixture.argtypes=[shared.Crypt,C.c_bool,C.c_int]
    native.allow_form.argtypes=[C.c_bool,*([C.c_char_p]*5)]
    native.allow_form.restype=C.c_bool
    native.submit.argtypes=[C.POINTER(C.c_char),C.c_size_t]
    native.get.argtypes=[C.POINTER(P)]
    return native,record


def certificate(work,label,issuer=None,kind=None,expired=False):
    key=ec.generate_private_key(ec.SECP256R1())
    now=DT.datetime.now(DT.timezone.utc)
    subject=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,label)])
    builder=(x509.CertificateBuilder().subject_name(subject)
             .issuer_name(issuer[0].subject if issuer else subject).public_key(key.public_key())
             .serial_number(x509.random_serial_number())
             .not_valid_before(now-DT.timedelta(hours=2 if expired else 1))
             .not_valid_after(now+DT.timedelta(minutes=-5 if expired else 60))
             .add_extension(x509.BasicConstraints(ca=issuer is None,path_length=0 if issuer is None else None),True)
             .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()),False)
             .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(
                 issuer[1].public_key() if issuer else key.public_key()),False))
    if issuer is None:
        builder=builder.add_extension(x509.KeyUsage(
            digital_signature=False,content_commitment=False,key_encipherment=False,data_encipherment=False,
            key_agreement=False,key_cert_sign=True,crl_sign=True,encipher_only=None,decipher_only=None),True)
    if kind is not None:
        builder=builder.add_extension(x509.ExtendedKeyUsage([kind]),True)
        builder=builder.add_extension(x509.KeyUsage(
            digital_signature=True,content_commitment=False,key_encipherment=False,data_encipherment=False,
            key_agreement=False,key_cert_sign=False,crl_sign=False,encipher_only=None,decipher_only=None),True)
    if kind==ExtendedKeyUsageOID.SERVER_AUTH:
        builder=builder.add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),False)
    cert=builder.sign(issuer[1] if issuer else key,hashes.SHA256())
    cp=work/(label+".crt"); kp=work/(label+".key")
    cp.write_bytes(cert.public_bytes(SER.Encoding.PEM))
    kp.write_bytes(key.private_bytes(SER.Encoding.PEM,SER.PrivateFormat.PKCS8,SER.NoEncryption()))
    return cert,key,cp,kp


def run(output):
    with tempfile.TemporaryDirectory(prefix="loom-board-config-loopback-") as td:
        work=Path(td)
        native,record=compile_native(work)
        raw=shared.callback(bytes(32)); native.open_fixture(raw,True,0)
        device_ca=certificate(work,"device-test-ca")
        config_ca=certificate(work,"model-config-test-ca")
        alien_ca=certificate(work,"unrelated-test-ca")
        server=certificate(work,"device-test",device_ca,ExtendedKeyUsageOID.SERVER_AUTH)
        allowed=certificate(work,"owner-config-test",config_ca,ExtendedKeyUsageOID.CLIENT_AUTH)
        alien=certificate(work,"unrelated-test",alien_ca,ExtendedKeyUsageOID.CLIENT_AUTH)
        expired=certificate(work,"expired-config-test",config_ca,ExtendedKeyUsageOID.CLIENT_AUTH,True)
        device_tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        device_tls.minimum_version=ssl.TLSVersion.TLSv1_2
        device_tls.verify_mode=ssl.CERT_REQUIRED
        device_tls.load_cert_chain(server[2],server[3])
        device_tls.load_verify_locations(cafile=config_ca[2])
        html=(AT/"model_config.html").read_bytes()
        hits=[]
        erased=[]
        identity=""
        def field(s):
            return s.encode("ascii") if s is not None and s.isascii() else None

        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def reply(self,status,data=b""):
                self.send_response(status)
                self.send_header("Cache-Control","no-store")
                self.send_header("Content-Security-Policy",
                                 "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
                self.send_header("Referrer-Policy","no-referrer")
                self.send_header("X-Content-Type-Options","nosniff")
                self.send_header("Content-Type","text/html; charset=utf-8")
                self.send_header("Content-Length",str(len(data)))
                self.end_headers()
                if self.command!="HEAD": self.wfile.write(data)
            def do_GET(self):
                if self.path==ROUTE and self.headers.get("Host")==identity and self.connection.getpeercert():
                    self.reply(200,html)
                else:
                    self.reply(404)
            do_HEAD=do_GET
            def do_POST(self):
                if not native.allow_form(bool(self.connection.getpeercert()),field(self.path),field(identity),
                                         field(self.headers.get("Host")),field(self.headers.get("Origin")),
                                         field(self.headers.get("Content-Type"))):
                    return self.reply(403)
                try:
                    n=int(self.headers.get("Content-Length",""))
                except ValueError:
                    return self.reply(400)
                if not 1<=n<=1280:
                    return self.reply(400)
                self.connection.settimeout(2)
                data=C.create_string_buffer(n)
                if self.rfile.readinto(data)!=n: return self.reply(400)
                hits.append(native.submit(data,n))
                erased.append(not any(data.raw))
                code={1:200,2:200,0:422,3:409,4:503,5:500,6:500}[hits[-1]]
                msg={200:b"Saved.",422:b"Invalid model settings.",409:b"Enter the new API key.",503:b"Protected storage is unavailable.",500:b"Could not save."}[code]
                self.reply(code,msg)

        listener=HTTPServer(("127.0.0.1",0),Handler)
        identity=f"127.0.0.1:{listener.server_port}"
        listener.socket=device_tls.wrap_socket(listener.socket,server_side=True)
        thread=Thread(target=listener.serve_forever,daemon=True)
        thread.start()
        cases=[]
        try:
            def context(ca=device_ca,peer=allowed):
                ctx=ssl.create_default_context(cafile=ca[2])
                ctx.minimum_version=ssl.TLSVersion.TLSv1_2
                assert ctx.verify_mode==ssl.CERT_REQUIRED and ctx.check_hostname
                if peer: ctx.load_cert_chain(peer[2],peer[3])
                return ctx
            good=context()
            def request(method="POST",uri=ROUTE,body=None,headers=None,client=good):
                conn=http.client.HTTPSConnection("127.0.0.1",listener.server_port,context=client,timeout=3)
                try:
                    conn.request(method,uri,body,headers or {})
                    res=conn.getresponse()
                    data=res.read()
                    assert TEST_KEY not in data and TEST_KEY_2 not in data
                    return res.status,res.headers,data
                finally:
                    conn.close()
            opts=dict(p="0",u="https://models.invalid/v1",m="o3",e="2",r="1",k=TEST_KEY.decode())
            def form(**changes): return urlencode({**opts,**changes}).encode()
            headers={"Origin":"https://"+identity,"Content-Type":FORM}
            for name,client in (("reject untrusted server",context(alien_ca)),
                                ("reject missing client",context(peer=None)),
                                ("reject unrelated client",context(peer=alien)),
                                ("reject expired client",context(peer=expired))):
                try:
                    request(body=form(),headers=headers,client=client)
                    raise AssertionError(name)
                except (ssl.SSLError,ConnectionResetError,BrokenPipeError):
                    pass
                assert not record.exists() and not hits
                cases.append(name)
            status,heads,body=request("GET")
            assert status==200 and b'<form action="/loom/config" method="post"' in body
            assert b'name="k" type="password"' in body and b"TEST-ONLY" not in body
            assert heads["Cache-Control"]=="no-store" and "frame-ancestors 'none'" in heads["Content-Security-Policy"]
            assert request("HEAD")[2]==b"" and request("GET",ROUTE+"?anything=1")[0]==404
            assert not record.exists() and not hits
            cases.append("GET/HEAD restricted form without data or state change")
            for name,uri,h in (("wrong path","/other",headers),("query not accepted",ROUTE+"?x=1",headers),
                    ("no origin",ROUTE,{"Content-Type":FORM}),
                    ("different origin",ROUTE,{**headers,"Origin":"https://outside.invalid"}),
                    ("plaintext origin",ROUTE,{**headers,"Origin":"http://"+identity}),
                    ("wrong host",ROUTE,{**headers,"Host":"unrelated.invalid"}),
                    ("wrong form type",ROUTE,{**headers,"Content-Type":"application/json"})):
                assert request(uri=uri,body=form(),headers=h)[0]==403 and not record.exists() and not hits
                cases.append(name)
            assert not native.allow_form(False,ROUTE.encode(),identity.encode(),identity.encode(),
                    headers["Origin"].encode(),FORM.encode())
            cases.append("no route grant from HTTP fields")
            assert request(body=form(),headers=headers)[0]==200 and TEST_KEY not in record.read_bytes()
            out=P()
            assert native.get(C.byref(out))==1 and out.key==TEST_KEY and out.effort==2
            cases.append("browser form->mTLS->native encrypted model record")
            baseline=record.read_bytes()
            assert request(body=form(r="0",k="",m="o3-mini",e="3"),headers=headers)[0]==200
            assert native.get(C.byref(out))==1 and out.key==TEST_KEY and out.model==b"o3-mini" and out.effort==3
            cases.append("changed model with retained key, no secret readback")
            baseline=record.read_bytes()
            for case,data,expected in (("endpoint changes need key",form(r="0",k="",u="https://other.invalid"),409),
                    ("unsupported effort",form(p="1",e="3"),422),("blank key on replace",form(k=""),422),
                    ("duplicate field",form()+b"&p=0",422),("invalid form field",form()+b"&unknown=0",422),
                    ("bounded receive",b"a"*1281,400)):
                assert request(body=data,headers=headers)[0]==expected and record.read_bytes()==baseline
                cases.append(case)
            native.open_fixture(raw,True,3)
            assert request(body=form(k=TEST_KEY_2.decode()),headers=headers)[0]==500 and record.read_bytes()==baseline
            cases.append("production file-store error keeps prior value")
            native.open_fixture(raw,True,0)
            assert request(body=form(k=TEST_KEY_2.decode()),headers=headers)[0]==200
            assert native.get(C.byref(out))==1 and out.key==TEST_KEY_2 and TEST_KEY_2 not in record.read_bytes()
            cases.append("replacement commits through existing Settings format")
            assert len(erased)==len(hits) and all(erased)
            cases.append("request bodies cleared after native consumption")
        finally:
            listener.shutdown()
            listener.server_close()
            thread.join(4)
    result=dict(result="PASS",scenarios=len(cases),checks=cases,scope="loopback fixture, native parser and storage",
        esp32_http_handler_linked_and_running=False,certificates="disposable test fixtures",device_connections=0,
        real_credentials=0,external_requests=0,firmware_writes=0)
    with Path(output).open("x") as f:
        print(json.dumps(result,indent=2),file=f)
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    run(sys.argv[1])
