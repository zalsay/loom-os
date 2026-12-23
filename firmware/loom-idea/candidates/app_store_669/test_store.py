"""Compile production handlers with Lua, a loopback HTTP origin and host IDF adapters."""
import sys, inspect, tempfile, types, shutil
from pathlib import Path
import subprocess, socket, secrets, time, json, os, shlex, http.client
sys.path.insert(0,str(Path(__file__).resolve().parent))
from build_store import PRIOR, HERE, BASE, OUT, direct, once, extend, extract
import test_direct as old

def route(d):
    tmp=d/'out'
    tmp.mkdir()
    types.FunctionType(direct.route.__code__,dict(vars(direct),OUT=tmp))(d)
    extend(d,tmp)
    assert (tmp/'config.html').read_bytes()==(OUT/'config.html').read_bytes()
    shutil.copyfile(PRIOR/'test_client.inc',d/'test_client.inc')
    for f in ['test_store.inc','store_test.lua']: shutil.copyfile(HERE/f,d/f)
    direct.patch(d/'test_bridge.inc',[
        ('#include "sta_static.c"','#include "test_client.inc"\n#include "sta_static.c"'),
        ('count==6','count==7')])
    direct.patch(d/'test_upload.inc',[
        ('#include "validator.inc"','#include "validator.inc"\n#include "test_store.inc"'),
        ('count == 6','count == 7'),
        ('    lua_close(vm);','    check_store();\n    lua_close(vm);')])

def harness(c):
    c=old.harness(c)
    for a,b in [('regs[6];','regs[7];'),('count<6','count<7'),('count==6','count==7'),
                ('max_uri_handlers==6','max_uri_handlers==7'),
                ('"/loom/apps/*":"/loom/upload"','"/loom/apps/*":count<6?"/loom/upload":"/loom/store"')]:
        c=once(c,a,b)
    return c

root=HERE.parents[3]/'server'
with tempfile.TemporaryDirectory() as work:
    tmp=Path(work)
    subprocess.run(['go','build','-o',tmp/'serve','.'],cwd=root,check=True)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    url='http://127.0.0.1:%d/store'%port
    os.environ.update(TEST_ORIGIN=url,LOOM_APP_PUBLISH_TOKEN=secrets.token_urlsafe())
    server=subprocess.Popen([tmp/'serve','serve','-root',tmp/'data','-port',str(port)])
    try:
        for i in range(50):
            try:
                conn=http.client.HTTPConnection("127.0.0.1",port,timeout=1)
                conn.request('GET','/store/catalog.json')
                assert conn.getresponse().status==200
                conn.close()
                break
            except ConnectionRefusedError: time.sleep(.05)
        cmd=[sys.executable,'-IB',str(root/'publish_app.py'),url]
        for key in ['664-noel-smooth','665-reef-smooth']:
            pkg,=BASE.parent.glob('*-'+key+'/org.*.lite.json')
            subprocess.run(cmd+[pkg],check=True)
        # Valid App bytes served under a different digest must be rejected.
        (tmp/'data'/'app-store'/('b'*64+'.json')).write_bytes(pkg.read_bytes())
        for flag,v in [('TEST_UPDATE','1.2.0'),('TEST_NEXT','1.3.0')]:
            data=json.loads(pkg.read_bytes())
            data['manifest']['version']=v
            file=tmp/(v+'.json')
            file.write_text(json.dumps(data))
            os.environ[flag]=shlex.join(cmd+[str(file)])
        src=once(inspect.getsource(old.test),"cj/'cJSON.c',js,'-o'","cj/'cJSON.c',js,'-lcurl','-o'")
        scope=dict(vars(old),OUT=OUT,route=route,harness=harness,extract=extract)
        exec(src,scope)
        scope['test'](tmp)
    finally:
        server.terminate()
        server.wait(timeout=5)
