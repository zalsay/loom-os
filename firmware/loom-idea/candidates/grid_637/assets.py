"""Repack only api/ui and ui/launcher in the 634 SYSTEM stream."""
from hashlib import sha256
from pathlib import Path
import re, shutil, sys, zlib

HERE=Path(__file__).resolve().parent
BOARD=HERE.parents[2]/'.build-cache/loom624-work/board'
BASE=BOARD/'inputs/s31'
SYS=Path('components/loom_system_assets')
WIDGETS=Path('third-party/esp-claw/components/lua_modules/lua_module_lvgl/src')
OUT=HERE.parents[2]/'.build-cache/loom637'

def once(s,old,new):
    if s.count(old)!=1: raise ValueError(old)
    return s.replace(old,new)
def span(s,start,stop,value):
    left=s.index(start)
    right=s.index(stop,left)
    return s[:left]+value+s[right:]

def patch(assets):
    launcher=assets['ui/launcher.lua'].decode()
    launcher=once(launcher,'new_kit(ui.lvgl, ui.app_layer, ui.app_width, ui.app_height)',
                  'new_kit(ui.lvgl, ui.app_layer, ui.app_width, ui.app_height, nil, true)')
    launcher=span(launcher,'        local footer = {action("Back", home)}','    local observing =',
                  '''        view.show {title="Settings", rows=rows, actions={action("Back", home)}}
    end
''')
    launcher=once(launcher,'                    home()\n                end, true)}}','                    home(1)\n                end, true)}}')
    launcher=span(launcher,'    home = function()','    local step = view.step',(HERE/'home.lua').read_text()+'\n')
    assets['ui/launcher.lua']=launcher.encode()
    kit=assets['api/ui.lua'].decode()
    kit=once(kit,'function M.new_kit(lv, root, width, height, wake)',
             'function M.new_kit(lv, root, width, height, wake, launcher)')
    kit=once(kit,'            if spec.rows then list(layer, body, spec.rows)', '''            if launcher and spec.desktop then
                spec.desktop(body, function(obj, event, fn)
                    assert(obj:on(event, function()
                        if layer == (modal or page) and not pending then
                            pending = fn
                            if wake then wake() end
                        end
                    end))
                end)
                return
            end
            if spec.rows then list(layer, body, spec.rows)''')
    assets['api/ui.lua']=kit.encode()

def extract():
    packed=(BOARD/'images/loom_system.bin').read_bytes()
    assert sha256(packed).digest() in (OUT.parent/'loom634/loom_app.bin').read_bytes()
    raw=zlib.decompress(packed,-15)
    head=(BASE/SYS/'loom_system_assets_generated.h').read_text()
    assets={}
    pos=0
    for name,offset,size,checksum in re.findall(r'\{"([^"]+)", (\d+)U, (\d+)U, \{([^}]+)\}',head):
        assert pos==int(offset)
        chunk=raw[pos:pos+int(size)]
        assert sha256(chunk).digest()==bytes(int(v,16) for v in re.findall('0x..',checksum))
        assets[name]=chunk
        pos+=len(chunk)
    assert len(assets)==74 and pos==len(raw)
    original=dict(assets)
    patch(assets)
    assert {k for k in assets if original[k]!=assets[k]}=={'api/ui.lua','ui/launcher.lua'}
    return assets

def prepare(main):
    assets=extract()
    raw=b''.join(assets.values())
    # Match the 571 encoder so 637 fits the same 18 sectors as 634.
    sys.path.insert(0,str(OUT/'pack'))
    from importlib.metadata import version
    import zopfli.zlib
    assert version('zopfli')=='0.2.3.post1'
    packed=zopfli.zlib.compress(raw,numiterations=15,blocksplittingmax=0)[2:-4]
    assert len(packed)<=0x12000 and zlib.decompress(packed,-15)==raw, len(packed)
    (OUT/'loom_system.bin').write_bytes(packed)
    system=main.parent/SYS
    shutil.copytree(BASE/SYS,system)
    def digest(b): return '{'+','.join(map(str,sha256(b).digest()))+'}'
    header=['#pragma once','#define LOOM_SYSTEM_ASSET_COUNT 74U',
            f'#define LOOM_SYSTEM_UNCOMPRESSED_BYTES {len(raw)}U',
            f'#define LOOM_SYSTEM_COMPRESSED_BYTES {len(packed)}U',
            'extern const unsigned char *loom624_system;',
            'static const unsigned char loom_system_whole_sha[32] = '+digest(raw)+';',
            'static const loom_system_asset_record_t loom_system_asset_records[] = {']
    pos=0
    for name,chunk in assets.items():
        header.append('    {"%s", %dU, %dU, %s},'%(name,pos,len(chunk),digest(chunk)))
        pos+=len(chunk)
    (system/'loom_system_assets_generated.h').write_text('\n'.join(header+['};','']))
    hashes=main/'tail_hashes.h'
    hashes.write_text('#define SYSTEM_BYTES %du\nstatic const unsigned char system_hash[32] = %s;\n#define UI_BYTES'%(len(packed),digest(packed))
                      + hashes.read_text().split('#define UI_BYTES',1)[1])
    widgets=main.parent/WIDGETS
    shutil.copytree(BASE/WIDGETS,widgets)
    shutil.copyfile(HERE/'swipe.inc',widgets/'swipe.inc')
    path=widgets/'lua_lvgl_core_widgets.c'
    c=once(path.read_text(),'#include "loom_stationary_press_569.inc"','#include "loom_stationary_press_569.inc"\n#include "swipe.inc"')
    c=once(c,'    if (opts.align_value &&', '''    const int tile=opts.has_opts ? lua_lvgl_get_opt_int_field(L,2,"loom_tile",0) : 0;
    if (opts.align_value &&''')
    c=once(c,'        if (stationary_press) {','''        if (tile && !loom637_bind(obj,tile)) {
            lv_obj_delete(obj);
            lua_lvgl_unlock();
            free(options);
            free(line_points);
            return luaL_error(L,"Loom tile allocation failed");
        }
        if (stationary_press) {''')
    path.write_text(c)
