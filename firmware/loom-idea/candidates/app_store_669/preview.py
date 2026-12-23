"""Run the image's launcher in the existing LVGL touch simulator."""
import sys, subprocess, tempfile, zlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from build_store import base, OUT, extract
import test_route as host
with tempfile.TemporaryDirectory() as work:
    d=Path(work)
    m=extract()
    assert zlib.decompress((OUT/'loom_system.bin').read_bytes(),-15)==b''.join(m.values())
    for name,raw in m.items():
        f=d/name
        f.parent.mkdir(exist_ok=True,parents=True)
        f.write_bytes(raw)
    src=(base.OUT/'preview/test.lua').read_text().split('\nlaunch(9)')[0]
    src=src.replace('lv.label(screen,{text="Loom OS",x=28,y=7,text_color="#FFFFFF"})','')
    (d/'test.lua').write_text(src+"""
local base,proposed,code,kb="","",0,0
local list={{name="Reef Lite",version="1.2.0",size=17624,id="reef",sha256="pkg"},
    {name="Noel Lite",version="1.1.0",size=12433,id="noel",sha256="pkg"},
    {name="Drift Reef",version="1.0.0",size=6543,id="old",sha256="pkg"},
    {name="Notes",version="1.1.0",size=123,id="notes",sha256="pkg"}}
function apps.store_source(set) if set then base=set;return true end; return base end
function apps.store_list(raw) return list end
local installed={reef="1.1.0",old="1.0.0"}
function apps.get(id) if installed[id] then return {manifest={version=installed[id]}} end end
function apps.store_action(item)
    local v=installed[item.id]
    return v and (v==item.version and "Open" or "Update") or "Install"
end
function apps.install_store(raw,item,verb)
    assert(raw=="body" and verb==apps.store_action(item))
    installed[item.id]=item.version
    return true
end
function owner.store(source,digest)
    if source=="source" then local p=proposed; proposed="";return p,"10.0.0.129" end
    if source=="" then code=0;return end
    if source then assert(source==base);code=2;kb=0 end
    return code,kb,code==200 and "body"
end
local function capture(name) wait(15);lv.capture(name..".ppm") end
launch(0)
tap(265,445);page("Tools");capture("tools")
tap(347,182);page("App Store");capture("store")
tap(190,278);page("Local apps");back("App Store")
tap(190,165);capture("setup")
proposed="https://apps.example.com/store"
tap(340,390);capture("source")
tap(340,390);assert(code==2)
code=200;capture("catalog")
assert(current.rows[1].value=="Update")
tap(340,390);assert(current.rows[1].label=="Notes")
back("App Store")
tap(190,150);capture("update")
tap(340,390);assert(code==2)
kb=12;capture("progress")
code=502;capture("retry")
assert(installed.reef=="1.1.0")
tap(340,390);code=200;capture("updated")
assert(installed.reef=="1.2.0")
back("App Store")
tap(190,225);capture("install")
tap(340,390);assert(code==2)
back("App Store");assert(code==0 and not installed.noel)
tap(190,225);tap(340,390);code=200;wait(20)
assert(installed.noel=="1.1.0")
tap(340,390);assert(opened=="noel")
print("PASS LVGL App Store: local, setup, approve, pages, update, failure, retry, cancel, install and open")
""")
    subprocess.run([base.OUT/'preview/fixture',d/'test.lua',d],cwd=d,timeout=16,check=True)
    for img in d.glob('*.ppm'):
        (OUT/(img.stem+'.png')).write_bytes(host.old.reef.fixture.preview.png(img))
