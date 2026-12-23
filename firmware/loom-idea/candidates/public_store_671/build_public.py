"""671: ship the public read-only store address. Preserve user-selected stores."""
from pathlib import Path
import gzip, inspect, json, re, sys, types
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.with_name('cos_store_670')))
import build_cos as prior
from build_cos import old, once, LIMIT
OUT=prior.OUT.with_name('loom671')
target=json.loads((HERE.parents[3]/'server/store.json').read_text())
URL='https://{bucket}.cos.{region}.myqcloud.com/{prefix}'.format(**target)
assert len(URL)<=LIMIT and re.fullmatch(r'https://[a-z0-9.-]+/[a-zA-Z0-9_/-]+',URL)

def extract():
    m=prior.extract()
    s=m['ui/launcher.lua'].decode()
    s=once(s,'base=ok and saved or ""', 'base=ok and saved and saved~="" and saved or "'+URL+'"')
    a=s.index('        elseif base~="" then load()')
    b=s.index('\n    end',a)
    m['ui/launcher.lua']=(s[:a]+'''        elseif ip=="" then message("Wi-Fi offline","Connect in Tools > Wi-Fi",nil,catalog,online)
        else load() end'''+s[b:]).encode()
    return m

def extend(main,out):
    prior.extend(main,out)
    page=out/'config.html'
    html=once(page.read_text(),'https://loom-1250000000.cos.ap-guangzhou.myqcloud.com/store',URL)
    html=once(html,'Set the store address once.', 'LoomOS has a default public store. To switch stores, send a new address.')
    page.write_text(html)
    raw=gzip.compress(page.read_bytes(),mtime=0)
    (main/'public_config_page_571.h').write_text('#define LOOM_CFG_PUBLIC_GZIP 1\nstatic const unsigned char loom_public_config_page[]={' + ','.join(map(str,raw))+'};\n')

def build():
    scope=dict(vars(old),OUT=OUT,extract=extract,extend=extend)
    scope['prepare']=types.FunctionType(old.prepare.__code__,scope)
    exec(inspect.getsource(old.build).replace('669','671'),scope)
    scope['build']()
    meta=OUT/'BUILD.json'
    data=json.loads(meta.read_text())
    data['resident_http'].update(store_base_max=LIMIT,store_catalog='catalog.json',store_default=URL)
    meta.write_text(json.dumps(data,indent=2)+'\n')

if __name__=='__main__':
    if not __debug__: raise RuntimeError('checks required')
    build()
