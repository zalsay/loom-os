"""Run 669's web/LVGL/native fixtures against 670 and a static directory."""
import sys, subprocess, os, tempfile, threading, json, shlex, functools
from pathlib import Path
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0,str(Path(__file__).resolve().parent))
from build_cos import old, OUT, PREV, HERE, extend, extract, once

domain='https://loom-apps-1250000000.cos.ap-guangzhou.myqcloud.com/store'
def web_and_touch():
    page=(PREV/'test_page.mjs').read_text()
    page=once(page,"new URL('../../../.build-cache/loom669/config.html', import.meta.url)",repr(str(OUT/'config.html')))
    page=once(page,'https://example.org/store',domain)
    page=once(page,"'file:///bad',","'https://host/'+'a'.repeat(128),'file:///bad',")
    subprocess.run(['node','--input-type=module'],input=page,text=True,check=True)
    src=(PREV/'preview.py').read_text().replace('from build_store import base, OUT, extract','from build_store import base')
    src=once(src,'https://apps.example.com/store',domain)
    src=src.replace('tap(340,390);assert(code==2)','''while current.actions[2].label=="Next" do
    tap(340,390);assert(code==0);capture("source-last")
end
assert(current.actions[2].label=="Use store")
tap(340,390);assert(code==2)''',1)
    src=src.replace("sys.path.insert(0,str(Path(__file__).resolve().parent))","")
    exec(src,dict(globals()))

def static_test(tmp):
    src=(PREV/'test_store.py').read_text().split('root=HERE.parents')[0]
    src=once(src,'    direct.patch(d/\'test_bridge.inc\',[', '''    direct.patch(d/'test_store.inc',[
        ('    regs[6].handler(&r);', """
    const char *long_url="'''+domain+'''";
    r.body=long_url;
    r.content_len=strlen(long_url);
    regs[6].handler(&r);
    assert(status==200 && !strcmp(proposal,long_url));
    r.body=url;
    r.content_len=strlen(url);
    regs[6].handler(&r);""")])
    direct.patch(d/'test_bridge.inc',[''')
    scope=dict(__file__=str(PREV/'test_store.py'))
    exec(src,scope)
    scope.update(OUT=OUT,extract=extract,extend=extend)
    host=scope['old']
    import inspect
    run=once(inspect.getsource(host.test),"cj/'cJSON.c',js,'-o'","cj/'cJSON.c',js,'-lcurl','-o'")
    fixture=dict(vars(host),OUT=OUT,route=scope['route'],harness=scope['harness'],extract=extract)
    exec(run,fixture)
    fixture['test'](tmp)

if __name__=='__main__':
    web_and_touch()
    with tempfile.TemporaryDirectory() as work:
        tmp=Path(work)
        directory=tmp/'www'/'store'
        cmd=[sys.executable,'-IB',str(HERE.parents[3]/'server/publish_cos.py'),'--out',str(directory)]
        packages=[next(old.BASE.parent.glob('*-'+key+'/org.*.lite.json')) for key in ('664-noel-smooth','665-reef-smooth')]
        subprocess.run(cmd+packages,check=True)
        (directory/('b'*64+'.json')).write_bytes(packages[-1].read_bytes())
        for flag,v in [('TEST_UPDATE','1.2.0'),('TEST_NEXT','1.3.0')]:
            data=json.loads(packages[-1].read_bytes())
            data['manifest']['version']=v
            file=tmp/(v+'.json')
            file.write_text(json.dumps(data))
            os.environ[flag]=shlex.join(cmd+[str(file)])
        handler=functools.partial(SimpleHTTPRequestHandler,directory=str(directory.parent))
        with ThreadingHTTPServer(('127.0.0.1',0),handler) as server:
            os.environ['TEST_ORIGIN']='http://127.0.0.1:%d/store'%server.server_port
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try: static_test(tmp)
            finally: server.shutdown()
