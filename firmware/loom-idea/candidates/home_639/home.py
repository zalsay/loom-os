"""639: layer the Home title change on the exact 637 launcher and native Home."""
import shutil, sys, zlib
from pathlib import Path
from hashlib import sha256

HERE=Path(__file__).resolve().parent
GRID=HERE.with_name("grid_637")
sys.path.insert(0,str(GRID))
import assets
from assets import once
OUT=assets.OUT.with_name('loom639')
ARCHIVE=HERE.parents[3]/'copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录'
BASE=ARCHIVE/'2026-12-20-ep04-idea-637-home-grid'
DISPLAY=Path('components/loom_display')
CHANGED=['core/ui_runtime.lua','main.lua','ui/launcher.lua']

def extract():
    modules=assets.extract()
    packed=(BASE/'loom_system.bin').read_bytes()
    assert sha256(packed).hexdigest()=='ba4ccd4c5a49ef57f0e2a31fdd802c1f1965055368e6258bcc5eb2f330b758df'
    assert zlib.decompress(packed,-15)==b''.join(modules.values())
    original=modules.copy()
    def edit(key,a,b):
        modules[key]=once(modules[key],a.encode(),b.encode())
    # An app may still supply its own title. Start blank, including the first frame.
    edit('core/ui_runtime.lua','text = "Loom OS",','text = "",')
    edit('core/ui_runtime.lua','local new_title = text or "Loom OS"','local new_title = text or ""')
    edit('core/ui_runtime.lua','new_title == "Loom OS"','new_title == ""')
    edit('main.lua','ui_runtime.set_title("Loom OS")','ui_runtime.set_title("")')
    edit('main.lua','preserve the status title and its layout, not the color strip.',
         'leave the transparent status area blank on Home.')
    edit('ui/launcher.lua','local title=tools and "Tools" or "Apps"',
         'local title=tools and "Tools" or (current==1 and "LoomOS" or "Apps")')
    assert sorted(k for k in modules if modules[k]!=original[k])==CHANGED
    return modules

def prepare(main):
    # Reuse the same packer, native gesture glue and pinned Zopfli dependency.
    import types
    pack=types.FunctionType(assets.prepare.__code__,dict(vars(assets),extract=extract,OUT=OUT))
    sys.path.insert(0,str(assets.OUT/'pack'))
    pack(main)
    shutil.copytree(assets.BASE/DISPLAY,main.parent/DISPLAY)
    path=main.parent/DISPLAY/'loom_launcher_handoff.inc'
    path.write_text(once(path.read_text(),'"Open Loom"','"Open LoomOS"'))

def build():
    recipe=(GRID/'link.py').read_text()
    recipe=once(recipe,'from assets import HERE, OUT, BOARD, SYS, WIDGETS, once, prepare, extract, sha256',
                'from assets import HERE, BOARD, SYS, WIDGETS, once, sha256')
    recipe=once(recipe,"(SYS,'loom_system_assets.c','libloom_system_assets.a'),",
                "(DISPLAY,'loom_display.c','libloom_display.a'),\n            (SYS,'loom_system_assets.c','libloom_system_assets.a'),")
    recipe=once(recipe,'SYS=SYS,WIDGETS=WIDGETS','SYS=SYS,WIDGETS=WIDGETS,DISPLAY=DISPLAY')
    recipe=once(recipe,"changed=['api/ui.lua','ui/launcher.lua']","changed=CHANGED,base=637")
    recipe=recipe.replace("'637.elf'","'639.elf'").replace("'631','637'","'631','639'").replace("'637-link'","'639-link'")
    exec(compile(recipe,'639-link','exec'),dict(globals(),__name__='__main__'))
    app=(OUT/'loom_app.bin').read_bytes()
    assert b'Open LoomOS\0' in app and b'Open Loom\0' not in app
    assert zlib.decompress((OUT/'loom_system.bin').read_bytes(),-15)==b''.join(extract().values())
    print('PASS 639 native Home, SYSTEM and launcher titles')

if __name__=='__main__': build()
