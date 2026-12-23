"""Compile production handlers with Lua, a loopback HTTP origin and host IDF adapters."""
import sys, inspect, tempfile, threading, types, shutil
from pathlib import Path
from http.server import BaseHTTPRequestHandler,HTTPServer
sys.path.insert(0,str(Path(__file__).resolve().parent))
from build_ota import HERE, BASE, OUT, direct, once, extend, extract
import test_direct as old

class Origin(BaseHTTPRequestHandler):
    def do_GET(self):
        assert not self.headers.get('Authorization')
        data=(BASE.parent/'2026-12-20-ep04-idea-649-reef/org.loom-os.reef.json').read_bytes()
        body={'/oversize':b' '*65537,'/oversize-chunked':b' '*65537,
              '/bad':b'{"files":false}','/chunked':data.ljust(65536)}.get(self.path,data)
        self.send_response(302 if self.path=='/redirect' else 200)
        if self.path=='/redirect': self.send_header('Location','/valid')
        if self.path.endswith('chunked'):
            self.send_header('Transfer-Encoding','chunked')
            body=b'%x\r\n'%len(body)+body+b'\r\n0\r\n\r\n'
        else:
            self.send_header('Content-Length',str(len(body)+(1 if self.path=='/short' else 0)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self,*args): pass

def route(d):
    tmp=d/'out'
    tmp.mkdir()
    types.FunctionType(direct.route.__code__,dict(vars(direct),OUT=tmp))(d)
    extend(d,tmp)
    assert (tmp/'config.html').read_bytes()==(OUT/'config.html').read_bytes()
    for f in ['test_download.inc','test_client.inc']: shutil.copyfile(HERE/f,d/f)
    direct.patch(d/'test_bridge.inc',[
        ('#include "sta_static.c"','#include "test_client.inc"\n#include "sta_static.c"'),
        ('count==6','count==7')])
    direct.patch(d/'test_upload.inc',[
        ('#include "validator.inc"','#include "validator.inc"\n#include "test_download.inc"'),
        ('count == 6','count == 7'),
        ('    if(luaL_dostring(vm,"verify_install()"))','''    assert(unlink(U647_DIR "/org.loom-os.reef.json")==0);
    check_downloads();
    if(luaL_dostring(vm,"verify_install()"))''')])

def harness(c):
    c=old.harness(c)
    for a,b in [('regs[6];','regs[7];'),('count<6','count<7'),('count==6','count==7'),
                ('max_uri_handlers==6','max_uri_handlers==7'),
                ('"/loom/apps/*":"/loom/upload"','"/loom/apps/*":count<6?"/loom/upload":"/loom/ota"')]:
        c=once(c,a,b)
    return c

with HTTPServer(('127.0.0.1',0),Origin) as server, tempfile.TemporaryDirectory() as tmp:
    import os
    os.environ['TEST_ORIGIN']='http://127.0.0.1:%d'%server.server_port
    threading.Thread(target=server.serve_forever,daemon=True).start()
    src=once(inspect.getsource(old.test),"cj/'cJSON.c',js,'-o'","cj/'cJSON.c',js,'-lcurl','-o'")
    scope=dict(vars(old),OUT=OUT,route=route,harness=harness,extract=extract)
    exec(src,scope)
    try: scope['test'](Path(tmp))
    finally: server.shutdown()
