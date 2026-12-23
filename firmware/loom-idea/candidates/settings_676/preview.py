from pathlib import Path
import subprocess, tempfile, zlib
from build_settings import HERE, OUT, extract, old, once
import test_route as host

def preview():
    modules=extract()
    assert zlib.decompress((OUT/'loom_system.bin').read_bytes(),-15)==b''.join(modules.values())
    fixture=old.base.OUT/'preview'
    src=(fixture/'test.lua').read_text().split('\nlaunch(9)')[0]
    src=once(src,'lv.label(screen,{text="Loom OS",x=28,y=7,text_color="#FFFFFF"})','')
    with tempfile.TemporaryDirectory() as work:
        d=Path(work)
        for name,raw in modules.items():
            f=d/name
            f.parent.mkdir(exist_ok=True,parents=True)
            f.write_bytes(raw)
        (d/'test.lua').write_text(src+"\n"+(HERE/'touch.lua').read_text())
        result=subprocess.run([fixture/'fixture', d/'test.lua', d],cwd=d,timeout=20)
        for img in d.glob('*.ppm'):
            (OUT/(img.stem+'.png')).write_bytes(host.old.reef.fixture.preview.png(img))
        result.check_returncode()

if __name__=='__main__': preview()
