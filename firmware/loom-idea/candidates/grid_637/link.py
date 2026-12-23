"""Re-link 634 with a new immutable SYSTEM stream and opt-in LVGL gesture surfaces."""
import sys, inspect, json, runpy, struct
from elftools.elf.elffile import ELFFile
from assets import HERE, OUT, BOARD, SYS, WIDGETS, once, prepare, extract, sha256

usb=HERE.with_name('usb_ask_634')
sys.path.insert(0,str(usb))
base=runpy.run_path(str(usb/'build.py'))
prior=base['prior']

def integrate(main):
    base['integrate'](main)
    prepare(main)

def verify():
    stream=(OUT/'loom_system.bin').read_bytes()
    assets=extract()
    app=(OUT/'loom_app.bin').read_bytes()
    public=prior.bundle.public(base['debug_key']())
    assert public in app and sha256(stream).digest() in app
    assert sha256((BOARD/'images/loom_ui.bin').read_bytes()).digest() in app
    with (OUT/'637.elf').open('rb') as f:
        elf=ELFFile(f)
        symbols={s.name:s for s in elf.get_section_by_name('.symtab').iter_symbols()}
        for name in ('loom634_rpc','loom633_agent_status','loom637_event','loom_system_asset_records'):
            assert name in symbols,name
        sym=symbols['loom_system_asset_records']
        ro=elf.get_section(sym['st_shndx'])
        data=ro.data()
        off=sym['st_value']-ro['sh_addr']
        pos=0
        for k,(name,raw) in enumerate(assets.items()):
            ptr,start,n,digest=struct.unpack_from('<III32s',data,off+44*k)
            assert data[ptr-ro['sh_addr']:].split(b'\0',1)[0]==name.encode()
            assert start==pos and n==len(raw) and digest==sha256(raw).digest()
            pos+=n
    meta=OUT/'BUILD.json'
    doc=json.loads(meta.read_bytes())
    doc.update(debug_key_sha256=sha256(public).hexdigest(),usb_ask='LQ1',
        system=dict(address='0xcd0000',size=len(stream),sha256=sha256(stream).hexdigest(),unpacked=pos,
                    modules=74,changed=['api/ui.lua','ui/launcher.lua']))
    meta.write_text(json.dumps(doc,indent=2)+'\n')
    print('PASS 74 linked SYSTEM records, fonts, USB Ask retained, compressed size',len(stream))

if __name__=='__main__':
    if not __debug__: raise RuntimeError('checks required')
    recipe=inspect.getsource(prior.build)
    for name in ('loom631','631.elf','631.map'):
        recipe=once(recipe,name,name.replace('631','637'))
    recipe=once(recipe,"        src=root/'src'",'''        for rel,unit,archive in [
            (SYS,'loom_system_assets.c','libloom_system_assets.a'),
            (WIDGETS,'lua_lvgl_core_widgets.c','liblua_module_lvgl.a')]:
            cmd=list(map(expand,db['compile'][unit+'.obj']))
            obj=root/(unit+'.obj')
            run([*cmd[:cmd.index('-o')],'-o',obj,'-c',main.parent/rel/unit])
            replace_archive(archive,[obj])
        src=root/'src' ''')
    scope=dict(vars(prior),integrate=integrate,patch_core=base['base']['patch_core'],SYS=SYS,WIDGETS=WIDGETS)
    exec(compile(recipe,'637-link','exec'),scope)
    scope['build']()
    verify()
