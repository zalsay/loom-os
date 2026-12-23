"""656: keep native shell gestures out of Loom's borrowed LVGL pointer stream."""
import sys, inspect, json, shlex, subprocess, types
from pathlib import Path
from hashlib import sha256
from elftools.elf.elffile import ELFFile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.with_name('retry_install_654')))
import build_retry as prev
from build_retry import once, extract, assets
OUT=prev.OUT.with_name('loom656')
BASE=prev.BASE.with_name('2026-12-20-ep04-idea-654-install-retry')
STABLE=HERE.parents[1]/'.deps/display-build-496-stable-display'
DS=STABLE/'components/display_service/src'
UNIT='display_service_lvgl.c'

def touch_source(fixed):
    source=(DS/UNIT).read_bytes()
    assert sha256(source).hexdigest()=='2fca7ee0e4e67b9d585095ae453962c416dd14824538f77eac48093b69bf2e4d'
    if not fixed: return source.decode()
    return once(source.decode(),'    if (display_service_process_exit_gesture_internal(','''    /* No shell exit handler: the LVGL owner must see the entire drag, including
     * the point crossing the shell threshold, until a real release arrives. */
    if (session->exit_request_cb && display_service_process_exit_gesture_internal(''')

def prepare(main):
    types.FunctionType(prev.prepare.__code__,dict(vars(prev),OUT=OUT))(main)
    db=json.loads((STABLE/'build/compile_commands.json').read_bytes())
    row,=[r for r in db if Path(r['file'])==DS/UNIT]
    cmd=shlex.split(row['command'])
    assert cmd[-4]=='-o' and cmd[-2]=='-c' and '-Og' in cmd
    tool=Path(cmd[0]).parent
    archive=assets.BOARD/'inputs/oz-experiment/libdisplay_service.a'
    member=UNIT+'.obj'
    frozen=main/'original.o'
    frozen.write_bytes(subprocess.check_output([tool/'riscv32-esp-elf-ar','p',archive,member]))
    def reader(path):
        with path.open('rb') as fp:
            return ELFFile(fp).get_section_by_name('.text.display_service_lvgl_touch_read').data()
    for fixed in [False,True]:
        src=main/UNIT
        src.write_text(touch_source(fixed))
        args=['-Oz' if x=='-Og' else x for x in cmd[:-4]]
        subprocess.run([*args,'-iquote',DS,'-o',main/member,'-c',src],cwd=row['directory'],check=True)
        assert (reader(main/member)!=reader(frozen)) == fixed
    print('PASS original touch reader matches frozen code; guarded reader differs')

def build():
    src=inspect.getsource(prev.build)
    src=once(src,'        home.GRID=Path(tmp)', '''        link=once(link,'        for rel,unit,archive in [',
                  "        replace_archive('libdisplay_service.a',[main/'display_service_lvgl.c.obj'])\\n        for rel,unit,archive in [")
        home.GRID=Path(tmp)''')
    src=src.replace("'641','654'", "'641','656'").replace('base=652','base=654').replace('speech-profile-dev-654','speech-profile-dev-656').replace('654.elf','656.elf')
    src=once(src,"CHANGED=['core/apps.lua']",'CHANGED=[]')
    scope=dict(vars(prev),BASE=BASE,OUT=OUT,prepare=prepare)
    exec(src,scope)
    scope['build']()
    assert (BASE/'loom_system.bin').read_bytes()==(OUT/'loom_system.bin').read_bytes()
    assert 'libdisplay_service.a(display_service_lvgl.c.obj)' in (OUT/'656.map').read_text()
    meta=OUT/'BUILD.json'
    doc=json.loads(meta.read_bytes())
    doc['swipe_home']['shell_intercept']='only when exit_request_cb is registered'
    meta.write_text(json.dumps(doc,indent=2)+'\n')
    print('PASS 656 touch routing; byte-identical SYSTEM and HTTP page')

if __name__=='__main__': build()
