"""645: add the system Home gesture to the verified 643 foreground App UI."""
from pathlib import Path
import inspect, json, shutil, sys, types, zlib
from hashlib import sha256

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.with_name('http_643')))
import resident
from resident import once,patch,assets,home,voice

OUT=resident.OUT.with_name('loom645')
BASE=home.ARCHIVE/'2026-12-20-ep04-idea-643-http-service'
CHANGED=['api/ui.lua']

def extract():
    modules=resident.extract()
    packed=(BASE/'loom_system.bin').read_bytes()
    assert sha256(packed).hexdigest()=='a38e5d565ed9ede8e5ed2ba762e6b6572e40c7a211d9da7e00e7594d59ee9cae'
    assert zlib.decompress(packed,-15)==b''.join(modules.values())
    s=modules['api/ui.lua'].decode()
    # Only api.ui.new creates an App root; Launcher and Settings use new_kit directly.
    s=once(s,'    local root = lvgl.container(app_layer, {','''    local edge_height = 28
    height = height - edge_height
    local root = lvgl.container(app_layer, {''')
    s=once(s,'    local lv = make_lv_proxy(lvgl)', '''    -- A sibling stays above custom content and survives kit redraws and dialogs.
    local navigation = require("core.navigation")
    local function mount_edge()
        local edge = assert(lvgl.container(app_layer, {
            x=0, y=height, w=width, h=edge_height, pad=0, border_width=0,
            bg_color=theme.bg, bg_opa=255, radius=0, loom_tile=5,
        }))
        resources:add("ui_objects", edge, function(obj)
            if obj:is_valid() then obj:delete() end
            return true
        end)
        assert(edge:on("ready", resources:guard(function()
            navigation.clear()
            navigation.enqueue({type="home"})
        end)))
    end
    local ok = pcall(mount_edge)
    if not ok then return nil, errors.new("E_IO", "Could not create Home gesture") end

    local lv = make_lv_proxy(lvgl)''')
    modules['api/ui.lua']=s.encode()
    return modules

def widgets(folder):
    shutil.copyfile(HERE/'edge.inc',folder/'edge.inc')
    patch(folder/'swipe.inc',[
        ('static bool loom637_bind(lv_obj_t *obj,int mode)', '#include "edge.inc"\nstatic bool loom637_bind(lv_obj_t *obj,int mode)'),
        ('    if(mode==3 &&', '    if(mode==5) return edge645_bind(obj);\n    if(mode==3 &&')])

def prepare(main):
    scope=dict(vars(resident),OUT=OUT,extract=extract)
    scope['route']=types.FunctionType(resident.route.__code__,scope)
    types.FunctionType(resident.prepare.__code__,scope)(main)
    widgets(main.parent/assets.WIDGETS)

def build():
    src=inspect.getsource(voice.build).replace('641','645').replace('base=639','base=643').replace('speech-profile-dev-645','speech-profile-dev-641')
    scope=dict(vars(voice),prepare=prepare,extract=extract,OUT=OUT,CHANGED=CHANGED)
    exec(src,scope)
    scope['build']()
    data=(OUT/'loom_app.bin').read_bytes()
    assert all(s in data for s in (b'/loom/apps/',b'http_take',b'Code %u',b'X-Loom-App'))
    assert (OUT/'config.html').read_bytes()==(BASE/'config.html').read_bytes()
    assert b'edge645_event' in (OUT/'645.elf').read_bytes()
    meta=OUT/'BUILD.json'
    doc=json.loads(meta.read_bytes())
    prior=json.loads((BASE/'BUILD.json').read_bytes())
    assert doc['signer_sha256']==prior['signer_sha256'] and doc['debug_key_sha256']==prior['debug_key_sha256']
    doc.update(resident_http=prior['resident_http'],agent=prior['agent'],
               swipe_home=dict(start_bottom_px=28,up_px=64,max_ms=900,scope='foreground App'))
    meta.write_text(json.dumps(doc,indent=2)+'\n')
    print('PASS 645 swipe Home, unchanged config and Agent/USB identities')

if __name__=='__main__':build()
