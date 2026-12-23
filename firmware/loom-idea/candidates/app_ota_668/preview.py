"""Run the image's launcher in the existing LVGL touch simulator."""
import sys, subprocess, tempfile, zlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from build_ota import base, OUT, extract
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
local rev,code,kb=0,0,0
local source="https://apps.example.org"
local items={}
function apps.available()
    local copy={}
    for i,v in ipairs(items) do copy[i]=v end
    return copy
end
function owner.ota(start)
    if start then assert(start==rev and code~=2);code=2 end
    return rev,code,kb,code==0 and "http://10.0.0.129" or source,"demo"
end
local installed=false
function apps.install_local(id,item)
    assert(id=="demo" and items[1]==item)
    installed=true
    return true
end
launch(0)
tap(265,445);page("Tools")
tap(347,182);page("Install")
wait(10);lv.capture("catalog.ppm")
tap(190,145);page("OTA Online");wait(10);lv.capture("empty.ppm")
rev,code=1,1
wait(28);lv.capture("source.ppm")
tap(340,390);assert(code==2)
kb=13
wait(26);lv.capture("progress.ppm")
code=502;wait(26);lv.capture("failed.ppm")
tap(340,390);assert(code==2)
back("Install")
wait(24);page("Install")
tap(190,145);page("OTA Online")
items[1]={id="demo",name="Reef Lite",version="1.1.0"}
code=200
wait(24);page("Install app");lv.capture("review.ppm")
assert(not installed)
tap(340,390);assert(installed);page("Apps")
print("PASS LVGL: empty, URL arrival, tap, progress, failure, retry, Back, review and explicit install")
""")
    subprocess.run([base.OUT/'preview/fixture',d/'test.lua',d],cwd=d,timeout=16,check=True)
    for img in d.glob('*.ppm'):
        (OUT/(img.stem+'.png')).write_bytes(host.old.reef.fixture.preview.png(img))
