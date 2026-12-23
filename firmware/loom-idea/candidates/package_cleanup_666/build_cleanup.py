"""Build a 660-based, app-only package migration. No serial access."""
from hashlib import sha256
from pathlib import Path
import inspect, json, shutil, sys, types

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.with_name('home_route_660')))
import build_route as base
from build_route import once

OUT = base.OUT.with_name('loom666')
ARCHIVE = base.BASE.parent
BASE = ARCHIVE / '2026-12-20-ep04-idea-660-home-route'
ROWS = json.loads((HERE/'packages.json').read_bytes())

def header(directory):
    names = ('qa-a5-558-a','qa-a5-558-b','reef','reef.http','noel','noel.black','noel.lite','reef.lite')
    assert len(ROWS) == len(names)
    lines = []
    for i, (r, name) in enumerate(zip(ROWS, names)):
        prefix = 'packages/' if i < 3 else 'http-inbox/'
        assert r['path'] == prefix + 'org.loom-os.' + name + '.json'
        assert r['action'] == ('remove' if i < 6 else 'keep')
        data = (ARCHIVE / r['source']).read_bytes()
        assert 0 < len(data) == r['size'] <= 65536 and sha256(data).hexdigest() == r['sha256']
        assert json.loads(data)['manifest']['id'] == 'org.loom-os.' + name
        digest = ','.join(map(str,sha256(data).digest()))
        lines.append('    {LOOM_ROOT_DIR "/%s", %d, {%s}},' % (r['path'], len(data), digest))
    (directory/'packages666.h').write_text('\n'.join(lines)+'\n')

def prepare(main):
    types.FunctionType(base.prepare.__code__, dict(vars(base),OUT=OUT))(main)
    header(main)
    shutil.copyfile(HERE/'cleanup.inc',main/'cleanup.inc')
    c = main/'main.c'
    src = once(c.read_text(), 'static atomic_int loom_package_state', '#include "cleanup.inc"\nstatic atomic_int loom_package_state')
    c.write_text(once(src, '    atomic_store(&loom_package_state, status);',
        '    if (status == ESP_OK) atomic_store(&cleanup_result, cleanup666());\n    atomic_store(&loom_package_state, status);'))
    ctl = main/'loom_launcher_control.inc'
    src = once(ctl.read_text(), '    const bool grip_query=', '    const bool cleanup_query=p && !submit && p[0]==0x4b;\n    const bool grip_query=')
    src = once(src, '!grip_query && !wifi_query','!cleanup_query && !grip_query && !wifi_query')
    src = once(src, 'if(grip_query || wifi_query', 'if(cleanup_query || grip_query || wifi_query')
    ctl.write_text(once(src,'out+8,grip_query?', 'out+8,cleanup_query?atomic_load(&cleanup_result):grip_query?'))

def build():
    # Retain 660 gesture symbols, but change the generated artifact names.
    recipe = inspect.getsource(base.build)
    for s in ("'641','660'", 'speech-profile-dev-660', "'660.elf'", 'PASS 660'):
        recipe = recipe.replace(s, s.replace('660','666'))
    recipe = once(recipe,'base=658','base=660')
    recipe = once(recipe,"k.replace('656','660')","k.replace('656','666')")
    ns = dict(vars(base), OUT=OUT, BASE=BASE, prepare=prepare)
    exec(recipe,ns)
    ns['build']()
    app = (OUT/'loom_app.bin').read_bytes()
    for r in ROWS:
        assert ('/nand/loom-os/'+r['path']).encode()+b'\0' in app
    assert b'/nand/loom-os/.pkg-clean-666\0' in app
    for file in ('config.html','loom_system.bin'):
        assert (OUT/file).read_bytes() == (BASE/file).read_bytes()
    meta = OUT/'BUILD.json'
    doc = json.loads(meta.read_bytes())
    doc['cleanup'] = dict(files=[r['path'] for r in ROWS[:6]], retained=[r['path'] for r in ROWS[6:]], usb_status='K',one_shot=True)
    meta.write_text(json.dumps(doc,indent=2)+'\n')
    print('PASS 666: fixed catalog, app only; unchanged 660 SYSTEM and config page')

if __name__ == '__main__':
    if not __debug__: raise RuntimeError('assertions required')
    build()
