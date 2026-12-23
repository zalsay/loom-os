"""Replay identical App inputs through the real display reader, LVGL adapter, timers and UI."""
import types, inspect, tempfile, shutil
from pathlib import Path
from build_grip import prior,HERE,OUT,BASE,once,touch_source
import test_swipe as old

def bridge(work):
    c=types.FunctionType(old.bridge.__code__,dict(vars(old),touch_source=touch_source))(work)
    shutil.copyfile(HERE/'edge.inc',c.parent/'edge.inc')
    src=c.read_text()
    src=once(src,'    bool exit_gesture_tracking,','    lv_indev_t *lvgl_touch_indev;\n    bool exit_gesture_tracking,')
    src=once(src,'        session.lvgl_display=lv_display_get_default();','        session.lvgl_display=lv_display_get_default();\n        session.lvgl_touch_indev=device;')
    src=once(src,'#include "touch_functions.inc"','extern void loom658_touch(lv_indev_t *, int, int, int);\n#include "touch_functions.inc"')
    src=once(src,'static int open_setup(lua_State *L)', '''static int raw_point(lua_State *L) {
    point=(lv_point_t){luaL_checkinteger(L,1),luaL_checkinteger(L,2)};
    pointer_state=lua_toboolean(L,3)?LV_INDEV_STATE_PRESSED:LV_INDEV_STATE_RELEASED;
    lv_indev_set_mode(pointer, LV_INDEV_MODE_TIMER);
    return 0;
}
static int open_setup(lua_State *L)''')
    src=once(src,'{"pointer",pointer_trace}', '{"raw",raw_point},{"pointer",pointer_trace}')
    c.write_text(src)
    return c

def compile_and_run():
    reef=old.reef
    types.FunctionType(reef.compile_host.__code__,dict(vars(reef),bridge=bridge,OUT=OUT))()
    src=inspect.getsource(old.run_reef)
    src=once(src,"        if stock: env['STOCK654']='1'","        executable=prior.OUT if stock else OUT")
    src=once(src,"subprocess.run([OUT/","subprocess.run([executable/")
    scope=dict(vars(old),prior=prior,HERE=HERE,OUT=OUT,BASE=BASE)
    exec(src,scope)
    scope['run_reef'](True)
    scope['run_reef'](False)
    kit=reef.fixture.old
    # Old negative samples at 451 and -50 now deliberately count as Home;
    # replace them with points outside the widened area and below its threshold.
    test=(kit.HERE/'test.lua').read_text()
    test=once(test,'240,470,0,-50','240,470,0,-28')
    test=once(test,'230,451,0,-125','230,415,0,-125')
    test=once(test,'ticks(48)','ticks(62)')
    test=once(test,'swipe(40,452,15,-64)','swipe(234,427,15,-64)')
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp)/'test.lua').write_text(test)
        types.FunctionType(kit.exercise.__code__,dict(vars(kit),HERE=Path(tmp),OUT=OUT,extract=prior.extract))()

if __name__=='__main__':compile_and_run()
