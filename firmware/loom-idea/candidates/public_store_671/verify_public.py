"""Check the packed launcher and download public objects with the host transport."""
import sys, tempfile, os, inspect, subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from build_public import prior, URL, OUT, extend, extract, once
PREV=prior.PREV

def touch():
    script=(PREV/'preview.py').read_text()
    script=script.replace('from build_store import base, OUT, extract','from build_store import base')
    script=once(script,'assert(source==base)', 'assert(source==(base~="" and base or "'+URL+'"))')
    a=script.index('tap(190,165);capture("setup")')
    b=script.index('code=200;capture("catalog")',a)
    script=script[:a]+'''tap(190,165);assert(code==2 and base=="")
back("App Store")
proposed="https://apps.example.com/store"
tap(190,165);assert(code==0 and current.actions[2].label=="Use store")
tap(340,390);assert(base==proposed or base=="https://apps.example.com/store")
back("App Store")
tap(190,165);assert(code==2)
'''+script[b:]
    exec(script,dict(globals()))

def live(tmp):
    src=(PREV/'test_store.py').read_text().split('root=HERE.parents')[0]
    scope=dict(__file__=str(PREV/'test_store.py'))
    exec(src,scope)
    scope.update(OUT=OUT,extract=extract,extend=extend)
    host=scope['old']
    def route(d):
        scope['route'](d)
        prior.patch(d/'test_client.inc',[('assert(strstr(cfg->url,"http://127.0.0.1:")==cfg->url);',
            'assert(strstr(cfg->url,"'+URL+'/")==cfg->url);'),('3000L','8000L')])
        test=(d/'store_test.lua').read_text()
        a=test.index('local function catalog()')
        (d/'store_test.lua').write_text(test[:a]+'''local items=assert(apps.store_list(get()))
assert(#items>=2)
for _,item in ipairs(items) do
    local raw=get(item.sha256)
    assert(#raw==item.size and require("json").decode(raw).manifest.id==item.id)
    print("PASS public HTTPS",item.id,item.version,#raw)
end
''')
    os.environ['TEST_ORIGIN']=URL
    run=once(inspect.getsource(host.test),"cj/'cJSON.c',js,'-o'","cj/'cJSON.c',js,'-lcurl','-o'")
    fixture=dict(vars(host),OUT=OUT,route=route,harness=scope['harness'],extract=extract)
    exec(run,fixture)
    fixture['test'](tmp)

if __name__=='__main__':
    touch()
    with tempfile.TemporaryDirectory() as tmp: live(Path(tmp))
