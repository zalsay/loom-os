"""Exercise the actual decoded launcher, grid gestures, LVGL and native setup overlays."""
from assets import *
import sys,runpy,subprocess
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
import struct

def bridge(work):
    fixture=runpy.run_path(str(HERE.with_name('agent_feedback_633')/'test_ui.py'))
    import build as prior
    integration=runpy.run_path(str(HERE.with_name('agent_feedback_633')/'build.py'))
    main=fixture['generate'](work,integration['integrate'],False)
    src=(HERE.with_name('ui_kit_511')/'preview.c').read_text()
    for name in ('swipe.inc',):
        shutil.copyfile(HERE/name,main/name)
    for name in ('pointer_trace.inc','loom_stationary_press_569.inc'):
        shutil.copyfile(HERE.with_name('button_stability_569')/name,main/name)
    prefix=(main/'fixture.c').read_text().split('static lv_color_t pixels')[0]
    fonts=(BASE/WIDGETS/'lua_lvgl_font.c').read_text()
    font=fonts[fonts.index('void lua_lvgl_apply_font_style_field(',fonts.index('/* Two compiled Latin')):].split('/* No dynamic')[0]
    src=once(src,'static int create(lua_State *L)',prefix+font+'''
#include "swipe.inc"
#include "loom_stationary_press_569.inc"
#include "pointer_trace.inc"
static int open_setup(lua_State *L) {
    s_resident_launcher.display=lv_display_get_default();
    return m575_lua_settings(L);
}
static int active_setup(lua_State *L) {
    lua_pushinteger(L,m575_ui?(int)m575_ui->page:-1);
    return 1;
}
static int create(lua_State *L)''')
    src=once(src,'    lv_obj_set_size(obj, option(L, "w", LV_SIZE_CONTENT), option(L, "h", LV_SIZE_CONTENT));',
        '''    int w=option(L,"w",-1),h=option(L,"h",-1);
    if(w>0 && h>0) lv_obj_set_size(obj,w,h);''')
    src=once(src,'    STYLE_INT(bg_opa);','    STYLE_INT(bg_opa); STYLE_INT(opa);')
    src=once(src,'    font_options(L, obj);\n    return wrap(L, obj);','''    font_options(L, obj);
    assert(loom637_bind(obj,option(L,"loom_tile",0)));
    if(type==2) loom_stationary_press_569(obj);
    return wrap(L, obj);''')
    src=once(src,'int ref; } callback_t;', 'int ref; lv_event_code_t code; } callback_t;')
    src=once(src,'lv_event_get_code(e) == LV_EVENT_CLICKED','lv_event_get_code(e) == cb->code')
    src=once(src,'    assert(!strcmp(luaL_checkstring(L, 2), "clicked"));','''    const char *name=luaL_checkstring(L,2);
    lv_event_code_t code=!strcmp(name,"clicked")?LV_EVENT_CLICKED:
        !strcmp(name,"ready")?LV_EVENT_READY:!strcmp(name,"cancel")?LV_EVENT_CANCEL:LV_EVENT_VALUE_CHANGED;''')
    src=once(src,'(callback_t){L, luaL_ref(L, LUA_REGISTRYINDEX)}','(callback_t){L, luaL_ref(L, LUA_REGISTRYINDEX),code}')
    src=once(src,'lv_tick_inc((uint32_t)luaL_checkinteger(L, 1)); return ok(L);','''lv_tick_inc((uint32_t)luaL_checkinteger(L, 1));
    if(pending_worker) { void (*fn)(void *)=pending_worker; pending_worker=NULL; fn(worker_arg); }
    lv_timer_handler(); return ok(L);''')
    src=once(src,'{"click", click},','{"pointer",pointer_trace},{"metrics",metrics},{"open_setup",open_setup},{"active_setup",active_setup},{"click", click},')
    (main/'preview.c').write_text(src)
    return main/'preview.c'

def png(src):
    raw=src.read_bytes().split(b'\n',3)[-1]
    assert len(raw)==480*480*3
    def chunk(tag,body):
        return struct.pack('>I',len(body))+tag+body+struct.pack('>I',zlib.crc32(tag+body))
    scan=b''.join(b'\0'+raw[i:i+1440] for i in range(0,len(raw),1440))
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',480,480,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(scan))+chunk(b'IEND',b'')

def test():
    out=OUT/'preview'
    out.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(prefix='loom637-host-') as folder:
        work=Path(folder)
        src=bridge(work)
        vendor=sys.modules['build'].agent.STABLE/'vendor/loom_frozen_components'
        lv=vendor/'lvgl__lvgl'
        lua=vendor/'georgik__lua'
        flags=['/usr/bin/clang','-std=c11','-O0','-D_DARWIN_C_SOURCE','-DLV_CONF_SKIP=1','-DLV_COLOR_DEPTH=16',
           '-DLV_DPI_DEF=130','-DLV_MEM_SIZE=1048576','-DLV_USE_THEME_DEFAULT=1','-DMAKE_LIB','-DCONFIG_LUA_MAXSTACK=1000000',
           '-DLV_FONT_MONTSERRAT_24=1','-DLV_FONT_MONTSERRAT_36=1','-I'+str(lv),'-I'+str(lua/'lua'),'-I'+str(lua/'include')]
        def compile_one(pair):
            i,source=pair
            obj=work/f'{i}.o'
            subprocess.run([*flags,'-c',source,'-o',obj],check=True,timeout=30)
            return obj
        with ThreadPoolExecutor(max_workers=6) as pool:
            objects=list(pool.map(compile_one,enumerate([src,lua/'lua/onelua.c']+sorted((lv/'src').rglob('*.c')))))
        exe=work/'fixture'
        subprocess.run(['/usr/bin/clang',*objects,'-o',exe],check=True,timeout=30)
        shutil.copyfile(exe,out/'fixture')
        (out/'fixture').chmod(0o700)
        exercise()

def exercise():
    out=OUT/'preview'
    assets=extract()
    with TemporaryDirectory(prefix='loom637-test-') as folder:
        work=Path(folder)
        for name,text in assets.items():
            path=work/name
            path.parent.mkdir(exist_ok=True,parents=True)
            path.write_bytes(text)
        try:
            subprocess.run([out/'fixture',HERE/'test.lua',str(work)],cwd=work,check=True,timeout=15)
        finally:
            for ppm in work.glob('*.ppm'): (out/(ppm.stem+'.png')).write_bytes(png(ppm))
if __name__=='__main__': test()
