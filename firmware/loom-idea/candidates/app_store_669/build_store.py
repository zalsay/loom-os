"""669: App Store and versioned updates. No flashing."""
from pathlib import Path
import gzip, inspect, json, shutil, sys, types, zlib
from hashlib import sha256

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.with_name('home_route_660')))
import build_route as base
from build_route import once
retry=base.prior.prev
direct=retry.prev
patch=direct.patch
OUT=base.OUT.with_name("loom669")
BASE=base.BASE.with_name("2026-12-21-ep04-idea-666-package-cleanup")


PRIOR=HERE.with_name('app_ota_668')

CHANGED=['ui/launcher.lua','core/apps.lua','core/app_runtime.lua','main.lua','api/ui.lua','core/ui_runtime.lua','core/control_pairing.lua']

def extract():
    m=base.extract()
    assert zlib.decompress((BASE/'loom_system.bin').read_bytes(),-15)==b''.join(m.values())
    s=m['ui/launcher.lua'].decode()
    start=s.index('    catalog = function()')
    a=s.index('        pages("Local apps", items, function(item)',start)
    b=s.index('        end, home)',a)
    review=s[s.index('\n',a)+1:b]
    s=s[:start]+'    local function review(item)\n'+review+'    end\n'+(HERE/'launcher.lua').read_text()+s[s.index('    function view.open_install()',b):]
    s=once(s,'{"Install", utf8.char','{"App Store", utf8.char')
    s=once(s,'function view.close()','function view.close()\n        leave()')
    s=once(s,'return catalog() == true','local_apps()\n        return true')
    m['ui/launcher.lua']=s.encode()
    s=m['core/apps.lua'].decode()
    s=once(s,'function M.check_upload(raw)','local function checked_package(raw)')
    s=once(s,'    if registry[id] or storage.exists(','''    return pkg
end

function M.check_upload(raw)
    local pkg=checked_package(raw)
    if not pkg then return false end
    local id=pkg.manifest.id
    if registry[id] or storage.exists(''')
    pos=s.index('    local record = safe_scan_one(current_paths.apps, id, {no_rollback = true})')
    end=s.index('-- Validate persisted state',pos)
    register='local function register_install(id,result)\n'+s[pos:end]
    s=s[:pos]+'    return register_install(id,result)\nend\n\n'+s[end:]
    s=once(s,'function M.install_local',register+(HERE/'apps.lua').read_text()+'\nfunction M.install_local')
    m['core/apps.lua']=s.encode()
    m['core/app_runtime.lua']=once(m['core/app_runtime.lua'].decode(),'record.pending_version = nil',
        'record.pending_version = nil\n                record.pending_update = false').encode()
    # Stay inside the existing 18 sectors. Keep line numbers for debugging.
    for key in CHANGED:
        import re
        assert not re.search(rb'\[=*\[|\\\r?\n|\\z',m[key])
        m[key]=re.sub(rb'(?m)^[ \t]*--[^\n]*',b'',m[key])
    return m

def extend(main,out):
    page=out/'config.html'
    assert page.read_bytes()==(BASE/'config.html').read_bytes()
    html=once(page.read_text(),'Upload App</a>', 'Upload App</a> · <a style="color:var(--accent)" href="#store">App Store</a>')
    html=html.replace('Tools → Install','Tools → App Store → Local apps')
    page.write_text(once(html,'</main>',(HERE/'store.html').read_text()+'</main>'))
    raw=gzip.compress(page.read_bytes(),mtime=0)
    (main/'public_config_page_571.h').write_text('#define LOOM_CFG_PUBLIC_GZIP 1\nstatic const unsigned char loom_public_config_page[]={' +
                                               ','.join(map(str, raw))+'};\n')
    for f in ['store.inc','store.h','owner.inc']:
        shutil.copyfile(HERE/f,main/f)
    # Reuse 668's bounded transport only. Store packages bypass the local inbox.
    transport=(PRIOR/'download.inc').read_text()
    src=transport[transport.index('#include "ota.h"'):transport.index('static esp_err_t queue668')]
    src+=transport[transport.index('static int fetch668'):transport.index('static void worker668')]
    (main/'transport.inc').write_text(src)
    shutil.copyfile(PRIOR/'ota.h',main/'ota.h')
    patch(main/'upload.inc',[
        ('static bool json647(const char *s, size_t n)', 'static bool store_json(const char *s, size_t n,const char *array)'),
        ('cJSON_GetObjectItemCaseSensitive(doc, "files")','cJSON_GetObjectItemCaseSensitive(doc, array)'),
        ('json647(r->raw, n)','store_json(r->raw, n,"files")'),
        ('Open Tools > Install','Open Tools > App Store > Local apps')])
    patch(main/'sta_static.c',[
        ('static uint32_t live_addr;', 'static _Atomic uint32_t live_addr;'),
        ('#include "upload.inc"','#include "upload.inc"\n#include "transport.inc"\n#include "store.inc"'),
        ('opts.max_uri_handlers = 6;', 'opts.max_uri_handlers = 7;'),
        ('    if (err == ESP_OK) err = httpd_register_uri_handler(listener, &upload);','''    if (err == ESP_OK) err = httpd_register_uri_handler(listener, &upload);
    const httpd_uri_t store_route = {.uri="/loom/store",.method=HTTP_POST,.handler=propose_store};
    if (err == ESP_OK) err = httpd_register_uri_handler(listener, &store_route);''')])

def prepare(main):
    # 666 only added the one-shot cleanup. Keep its completed result on NAND,
    # but retire that migration and all deletion paths in the next image.
    prev=types.ModuleType('retry669')
    vars(prev).update(vars(retry),extract=extract)
    prev.prepare=types.FunctionType(retry.prepare.__code__,vars(prev))
    touch=types.ModuleType('touch669')
    vars(touch).update(vars(base.prior),prev=prev)
    touch.prepare=types.FunctionType(base.prior.prepare.__code__,vars(touch))
    types.FunctionType(base.prepare.__code__,dict(vars(base),prior=touch,OUT=OUT))(main)
    extend(main,OUT)
    patch(main/'loom_launcher_control_lua.inc',[
        ('#include "validator.inc"','#include "validator.inc"\n#include "owner.inc"'),
        ('{"upload_poll",upload647_poll}', '{"store",store_lua},{"upload_poll",upload647_poll}')])

def build():
    recipe=inspect.getsource(retry.build).split('    for file in (')[0]
    recipe=once(recipe,'        home.GRID=Path(tmp)', '''        link=once(link,'        for rel,unit,archive in [',
                  "        replace_archive('libdisplay_service.a',[main/'display_service_lvgl.c.obj'])\\n        for rel,unit,archive in [")
        home.GRID=Path(tmp)''')
    recipe=recipe.replace("'641','654'", "'641','669'").replace('base=652','base=666').replace('speech-profile-dev-654','speech-profile-dev-669').replace('654.elf','669.elf')
    recipe=once(recipe,"CHANGED=['core/apps.lua']","CHANGED="+repr(CHANGED))
    scope=dict(vars(retry),OUT=OUT,prepare=prepare,extract=extract)
    exec(recipe,scope)
    scope['build']()
    app=(OUT/'loom_app.bin').read_bytes()
    system=(OUT/'loom_system.bin').read_bytes()
    assert all(t in app for t in [b'/loom/store\0',b'/loom/upload\0',b'loom_store\0',b'/nand/loom-os/http-inbox',sha256(system).digest()])
    assert b'.pkg-clean-666' not in app and len(app)<=0x2f0000
    assert b'loom660_touch' in (OUT/'669.elf').read_bytes()
    doc=json.loads((OUT/'BUILD.json').read_bytes())
    old=json.loads((BASE/'BUILD.json').read_bytes())
    for key in ('debug_key_sha256','signer_sha256'): assert doc[key]==old[key]
    for key in ('canvas','swipe_home','agent'): doc[key]=old[key]
    doc['resident_http']=dict(old['resident_http'],store='/loom/store',
        approval='Tools > App Store > Local apps',store_limit=65536)
    (OUT/'BUILD.json').write_text(json.dumps(doc,indent=2)+'\n')
    print('PASS 669 App Store, 660 touch, agent, upload, SYSTEM, no 666 migration')

if __name__=='__main__':
    if not __debug__: raise RuntimeError('checks required')
    build()
