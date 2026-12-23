"""Expose the LVGL canvas to foreground Apps. Keep the packed 650 SYSTEM and HTTP page."""
from pathlib import Path
from hashlib import sha256
import sys, json, shutil, tempfile, inspect, types, struct
from elftools.elf.elffile import ELFFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.with_name('open_upload_650')))
import build_direct as prev
from build_direct import once, patch, assets, voice, extract
OUT = prev.OUT.with_name('loom652')
BASE = prev.BASE.with_name('2026-12-20-ep04-idea-650-open-upload')
EXPORTS = ['container','label','button','process_events','canvas']

def prepare(main):
    scope=dict(vars(prev), OUT=OUT)
    scope['route']=types.FunctionType(prev.route.__code__, scope)
    types.FunctionType(prev.prepare.__code__, scope)(main)
    w=main.parent/assets.WIDGETS
    patch(w/'loom_borrow_lvgl.inc', [
        ('"button", "process_events"};', '"button", "process_events", "canvas"};')])
    shutil.copyfile(HERE/'canvas.inc',w/'canvas.inc')
    patch(w/'lua_lvgl_core_widgets.c', [
        ('#include "swipe.inc"', '#include "swipe.inc"\n#include "canvas.inc"'),
        ('    lua_lvgl_parse_opts(L, 2, &opts);', '''    lua_lvgl_parse_opts(L, 2, &opts);
    lv_color_format_t canvas_format = LV_COLOR_FORMAT_RGB565;
    if (type == LUA_LVGL_OBJ_CANVAS) canvas_format = canvas652_format(L, &opts);'''),
        ('''    if (opts.has_opts) {
        lua_lvgl_apply_complex_widget_opts(L, created_ud, type);''',
        '''    if (type == LUA_LVGL_OBJ_CANVAS) {
        if (!canvas652_attach(obj, created_ud->record, opts.w, opts.h, canvas_format)) {
            lv_obj_delete(obj);
            lua_lvgl_unlock();
            return luaL_error(L, "canvas PSRAM allocation failed");
        }
    } else if (opts.has_opts) {
        lua_lvgl_apply_complex_widget_opts(L, created_ud, type);''')])

def exports(elf_path,app):
    assert sha256(elf_path.read_bytes()).digest()==app[0xb0:0xd0]
    with elf_path.open('rb') as f:
        elf=ELFFile(f)
        sym,=elf.get_section_by_name('.symtab').get_symbol_by_name('functions.0')
        section=elf.get_section(sym['st_shndx'])
        ro=section.data()
        base=section['sh_addr']
        offset=sym['st_value']-base
        table=ro[offset:offset+sym['st_size']]
        assert table in app
        return [ro[p-base:p-base+48].split(b'\0')[0].decode() for p, in struct.iter_unpack('<I',table)]

def build():
    # Replace both LVGL units in one temporary archive; never mutate the frozen 624 inputs.
    with tempfile.TemporaryDirectory() as tmp:
        home=types.ModuleType('home652')
        vars(home).update(vars(voice.home))
        link=(home.GRID/'link.py').read_text()
        link=once(link,'            replace_archive(archive,[obj])',"""            if unit=='lua_lvgl_core_widgets.c':
                runtime='lua_lvgl_runtime.c'
                cmd=list(map(expand,db['compile'][runtime+'.obj']))
                runtime_obj=root/(runtime+'.obj')
                run([*cmd[:cmd.index('-o')],'-o',runtime_obj,'-c',main.parent/rel/runtime])
                replace_archive(archive,[obj,runtime_obj])
            else:
                replace_archive(archive,[obj])""")
        home.GRID=Path(tmp)
        (home.GRID/'link.py').write_text(link)
        src=inspect.getsource(voice.build).replace('641','652').replace('base=639','base=650').replace('speech-profile-dev-652','speech-profile-dev-641')
        scope=dict(vars(voice),home=home,prepare=prepare,extract=extract,OUT=OUT,CHANGED=[])
        exec(src,scope)
        scope['build']()
    app=(OUT/'loom_app.bin').read_bytes()
    assert exports(OUT/'652.elf',app)==EXPORTS
    assert b'canvas PSRAM allocation failed' in app and b'/loom/upload' in app
    for file in ('config.html','loom_system.bin'):
        assert (BASE/file).read_bytes()==(OUT/file).read_bytes()
    meta=OUT/'BUILD.json'
    doc=json.loads(meta.read_bytes())
    old=json.loads((BASE/'BUILD.json').read_bytes())
    for k in ('debug_key_sha256','signer_sha256','config_sha256'):
        assert doc[k]==old[k]
    for k in ('agent','swipe_home','resident_http'):
        doc[k]=old[k]
    doc.update(canvas=dict(exports=EXPORTS, memory='PSRAM', formats=['rgb565','argb8888']))
    meta.write_text(json.dumps(doc,indent=2)+'\n')
    print('PASS linked canvas export, PSRAM path, unchanged SYSTEM, HTTP page and identities')

if __name__=='__main__': build()
