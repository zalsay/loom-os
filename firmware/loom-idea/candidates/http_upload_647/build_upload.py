"""647: authenticated App package delivery to the existing Install catalog."""
from pathlib import Path
from hashlib import sha256
import gzip, inspect, json, shutil, sys, types, zlib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.with_name('swipe_home_645')))
import gesture as prior
from gesture import resident, voice, once, patch, assets

OUT = prior.OUT.with_name('loom647')
BASE = prior.home.ARCHIVE/'2026-12-20-ep04-idea-645-swipe-home'
CHANGED = ['core/apps.lua', 'core/manifest.lua', 'main.lua']

def extract():
    m = prior.extract()
    assert zlib.decompress((BASE/'loom_system.bin').read_bytes(), -15) == b''.join(m.values())
    apps = m['core/apps.lua'].decode()
    apps = once(apps, 'local function read_package(id)', 'local function read_package(id, source)')
    apps = once(apps, '    local file = storage.join_path(current_paths.root, "packages", id .. ".json")',
        '''    if source ~= "http-inbox" then source = "packages" end
    local file = storage.join_path(current_paths.root, source, id .. ".json")''')
    apps = assets.span(apps, 'function M.available()', 'function M.install_local',
                       (HERE/'inbox.lua').read_text() + '\n')
    m['core/apps.lua'] = once(apps, 'local pkg, err = read_package(id)',
                              'local pkg, err = read_package(id, expected and expected.source)').encode()
    # Preflight the same version and permission rules without staging files.
    m['core/manifest.lua'] = once(m['core/manifest.lua'].decode(),
        '    if not exists(entry_path) then',
        '''    local entry_exists
    if options.package_files then entry_exists = options.package_files[value.entry]
    else entry_exists = exists(entry_path) end
    if not entry_exists then''').encode()
    m['main.lua'] = once(m['main.lua'].decode(), '        app_http.poll_http()',
        '''        app_http.poll_http()
        if owner and owner.upload_poll then owner.upload_poll(apps.check_upload) end''').encode()
    return m

def route(main):
    types.FunctionType(resident.route.__code__, dict(vars(resident), OUT=OUT))(main)
    page = OUT/'config.html'
    assert page.read_bytes() == (BASE/'config.html').read_bytes()
    text = once(page.read_text(), 'Set up Voice / ASR</a>',
                'Set up Voice / ASR</a> · <a style="color:var(--accent)" href="#upload">Upload App</a>')
    text = once(text, '</main>', (HERE/'upload.html').read_text() + '</main>')
    page.write_text(text)
    compressed = gzip.compress(page.read_bytes(), mtime=0)
    (main/'public_config_page_571.h').write_text('#define LOOM_CFG_PUBLIC_GZIP 1\nstatic const unsigned char loom_public_config_page[]={' +
            ','.join(map(str, compressed)) + '};\n')
    for name in ('upload.h', 'upload.inc', 'validator.inc'):
        shutil.copyfile(HERE/name, main/name)
    patch(main/'gateway.inc', [
        ('static int h643_config(const char *body,size_t n)', 'static int auth647(const char *digits)'),
        ('if(!code || n<=11 || memcmp(prefix,body,11))', 'if(!code || !digits || memcmp(prefix+2,digits,8))'),
        ('    return loom_form_submit(body+11,n-11);', '''    return 0;
}
static int h643_config(const char *body,size_t n) {
    int denied=auth647(n>11 && !memcmp(body,"c=",2) && body[10]=='&' ? body+2 : NULL);
    return denied ? denied : loom_form_submit(body+11,n-11);'''),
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
    src = inspect.getsource(voice.build).replace('641','647').replace('base=639','base=645').replace('speech-profile-dev-647','speech-profile-dev-641')
    scope = dict(vars(voice), prepare=prepare, extract=extract, OUT=OUT, CHANGED=CHANGED)
    exec(src, scope)
    scope['build']()
    app = (OUT/'loom_app.bin').read_bytes()
    assert all(k in app for k in (b'/loom/upload', b'X-Loom-Code', b'upload_poll', b'/loom/apps/', b'/nand/loom-os/http-inbox'))
    assert b'edge645_event' in (OUT/'647.elf').read_bytes()
    meta = OUT/'BUILD.json'
    doc = json.loads(meta.read_bytes())
    old = json.loads((BASE/'BUILD.json').read_bytes())
    for key in ('signer_sha256','debug_key_sha256'):
        assert doc[key] == old[key]
    doc.update(agent=old['agent'], swipe_home=old['swipe_home'],
        resident_http=dict(old['resident_http'], upload='/loom/upload', upload_bytes=65536,
                           approval='Tools > Install', upload_type='application/json'))
    meta.write_text(json.dumps(doc, indent=2)+'\n')
    print('PASS 647 authenticated upload, same Agent and USB identities, swipe Home')

if __name__ == '__main__': build()
