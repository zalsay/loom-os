"""Render the packaged 639 runtime, including its real system bar, on the 637 LVGL fixture."""
from home import GRID, OUT, assets, extract, once
from tempfile import TemporaryDirectory
from pathlib import Path
from preview import png
import subprocess

def test():
    modules=extract()
    src=(GRID/'test.lua').read_text()
    src=assets.span(src,'local screen=lv.screen()','local kit=require("api.ui")','''package.loaded.lvgl=lv
local runtime=require("core.ui_runtime")
local ui=assert(runtime.init({require_touch=false,expected_width=480,expected_height=480,
    bg_color="#000000",system_bar_background=false,loom_home_title_x=24}))
lv.metrics("startup.tsv")
runtime.set_title("Notes")
lv.metrics("app.tsv")
runtime.set_title("")
''')
    src=once(src,'lv.capture("apps.ppm")','lv.capture("apps.ppm");lv.metrics("home.tsv")')
    src=once(src,'lv.capture("tools.ppm")','lv.capture("tools.ppm");lv.metrics("tools.tsv")')
    out=OUT/'preview'
    out.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory() as temp:
        work=Path(temp)
        for name,body in modules.items():
            path=work/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(body)
        (work/'test.lua').write_text(src)
        subprocess.run([assets.OUT/'preview/fixture',work/'test.lua',work],cwd=work,check=True,timeout=15)
        for stem,heading in [('startup',None),('app','Notes'),('home','LoomOS'),('tools','Tools')]:
            lines=[l.split('\t') for l in (work/(stem+'.tsv')).read_text().splitlines()]
            labels=[line for line in lines if line[1]=='label' and line[-1]]
            assert not any(l[-1]=='Loom OS' for l in labels)
            if heading: assert sum(l[-1]==heading for l in labels)==1
            if stem=='home':
                title,=[l for l in labels if l[-1]=='LoomOS']
                assert int(title[3])>=32 and int(title[4])<308
            if stem!='app': assert all(int(l[3])>=32 for l in labels)
        for file in work.glob('*.ppm'):
            (out/(file.stem+'.png')).write_bytes(png(file))
    print('PASS blank system title on startup and return; app title retained; LoomOS clear of Voice; Tools intact')

if __name__=='__main__': test()
