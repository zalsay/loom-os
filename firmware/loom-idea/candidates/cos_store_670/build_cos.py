"""670: support full COS virtual-hosted HTTPS addresses with the 669 store layout."""
from pathlib import Path
import gzip, inspect, json, sys, types
HERE=Path(__file__).resolve().parent
PREV=HERE.with_name("app_store_669")
sys.path.insert(0,str(PREV))
import build_store as old
from build_store import once, patch

OUT=old.OUT.with_name("loom670")
LIMIT=128

def extract():
    m=old.extract()
    s=m['ui/launcher.lua'].decode()
    start=s.index('            local host,path=address:match(')
    end=s.index('        elseif base~=""',start)
    m['ui/launcher.lua']=(s[:start]+(HERE/'source.lua').read_text()+s[end:]).encode()
    return m

def extend(main,out):
    old.extend(main,out)
    patch(main/'store.h',[('STORE_BASE_MAX = 48',f'STORE_BASE_MAX = {LIMIT}')])
    patch(main/'store.inc',[('char full[96], origin[96];',
        'char full[STORE_BASE_MAX+sizeof "/catalog.json"], origin[STORE_BASE_MAX+1];')])
    patch(main/'ota.h',[('char source[96];',f'char source[{LIMIT+1}];')])
    page=out/'config.html'
    patch(page,[('address.length > 48',f'address.length > {LIMIT}'),
                ('up to 48 characters',f'up to {LIMIT} characters'),
                ('https://apps.example.com/store','https://loom-1250000000.cos.ap-guangzhou.myqcloud.com/store')])
    raw=gzip.compress(page.read_bytes(),mtime=0)
    (main/'public_config_page_571.h').write_text('#define LOOM_CFG_PUBLIC_GZIP 1\nstatic const unsigned char loom_public_config_page[]={' +
                                               ','.join(map(str,raw))+'};\n')

def build():
    scope=dict(vars(old),OUT=OUT,extract=extract,extend=extend)
    scope['prepare']=types.FunctionType(old.prepare.__code__,scope)
    exec(inspect.getsource(old.build).replace('669','670'),scope)
    scope['build']()
    meta=OUT/'BUILD.json'
    data=json.loads(meta.read_text())
    data['resident_http'].update(store_base_max=LIMIT,store_catalog='catalog.json')
    meta.write_text(json.dumps(data,indent=2)+'\n')

if __name__=='__main__':
    if not __debug__: raise RuntimeError('checks required')
    build()
