"""650: upload JSON directly on the LAN. Configuration writes still require the device code."""
from pathlib import Path
import gzip, inspect, json, shutil, sys, types
HERE = Path(__file__).resolve().parent
PREV = HERE.with_name('http_upload_647')
sys.path.insert(0, str(PREV))
from build_upload import prior, resident, voice, once, patch, assets, extract
OUT = prior.OUT.with_name('loom650')
BASE = prior.home.ARCHIVE/'2026-12-20-ep04-idea-647-http-upload'
CHANGED = []

def route(main):
    types.FunctionType(resident.route.__code__, dict(vars(resident), OUT=OUT))(main)
    page = OUT/'config.html'
    assert page.read_bytes() == (prior.home.ARCHIVE/'2026-12-20-ep04-idea-645-swipe-home/config.html').read_bytes()
    text = once(page.read_text(), 'Set up Voice / ASR</a>',
                'Set up Voice / ASR</a> · <a style="color:var(--accent)" href="#upload">Upload App</a>')
    text = once(text, '</main>', (HERE/'upload.html').read_text() + '</main>')
    page.write_text(text)
    compressed = gzip.compress(page.read_bytes(), mtime=0)
    (main/'public_config_page_571.h').write_text('#define LOOM_CFG_PUBLIC_GZIP 1\nstatic const unsigned char loom_public_config_page[]={' +
            ','.join(map(str, compressed)) + '};\n')
    for name in ('upload.h', 'upload.inc', 'validator.inc'):
        shutil.copyfile((HERE if name == 'upload.inc' else PREV)/name, main/name)
    patch(main/'gateway.inc', [
        ('status==413?', 'status==422?"422 Unprocessable Content":status==429?"429 Too Many Requests":status==413?')])
    patch(main/'sta_static.c', [
        ('#include "gateway.inc"', '#include "gateway.inc"\n#include "upload.inc"'),
        ('opts.max_uri_handlers = 5;', 'opts.max_uri_handlers = 6;'),
        ('opts.stack_size = 8192;', 'opts.stack_size = 12288;'),
        ('    if (err == ESP_OK) err = httpd_register_uri_handler(listener, &write_app);', '''    if (err == ESP_OK) err = httpd_register_uri_handler(listener, &write_app);
    const httpd_uri_t upload = {.uri="/loom/upload",.method=HTTP_POST,.handler=receive647};
    if (err == ESP_OK) err = httpd_register_uri_handler(listener, &upload);''')])

def prepare(main):
    scope = dict(vars(resident), OUT=OUT, extract=extract, route=route)
    types.FunctionType(resident.prepare.__code__, scope)(main)
    prior.widgets(main.parent/assets.WIDGETS)
    patch(main/'loom_launcher_control_lua.inc', [
        ('#include "bridge.inc"', '#include "bridge.inc"\n#include "validator.inc"'),
        ('{"http_routes",h643_lua_routes}', '{"upload_poll",upload647_poll},{"http_routes",h643_lua_routes}')])

def build():
    src = inspect.getsource(voice.build).replace('641','650').replace('base=639','base=647').replace('speech-profile-dev-650','speech-profile-dev-641')
    scope = dict(vars(voice), prepare=prepare, extract=extract, OUT=OUT, CHANGED=CHANGED)
    exec(src, scope)
    scope['build']()
    app = (OUT/'loom_app.bin').read_bytes()
    assert all(k in app for k in (b'/loom/upload', b'upload_poll', b'/loom/apps/', b'/nand/loom-os/http-inbox'))
    assert b'edge645_event' in (OUT/'650.elf').read_bytes()
    assert b'X-Loom-Code' not in app and b'app-code' not in (OUT/'config.html').read_bytes()
    assert (OUT/'loom_system.bin').read_bytes() == (BASE/'loom_system.bin').read_bytes()
    meta = OUT/'BUILD.json'
    doc = json.loads(meta.read_bytes())
    old = json.loads((BASE/'BUILD.json').read_bytes())
    for key in ('signer_sha256','debug_key_sha256'):
        assert doc[key] == old[key]
    doc.update(agent=old['agent'], swipe_home=old['swipe_home'],
        resident_http=dict(old['resident_http'], upload='/loom/upload', upload_bytes=65536,
                           approval='Tools > Install', upload_type='application/json', upload_code_required=False))
    meta.write_text(json.dumps(doc, indent=2)+'\n')
    print('PASS 650 direct LAN upload, identical SYSTEM, same Agent and USB identities, swipe Home')

if __name__ == '__main__': build()
