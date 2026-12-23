"""Native LVGL input against 645's actual SYSTEM, App runtime and navigation handler."""
import inspect, shutil, types
from gesture import HERE, OUT, widgets, once, extract, patch
import preview643 as prior

def bridge(work):
    c=prior.bridge(work)
    widgets(c.parent)
    patch(c,[
        ('    assert(!strcmp(luaL_checkstring(L, -1), "none"));',
        '''    if(!strcmp(luaL_checkstring(L,-1),"vertical")) {
        lv_obj_set_scroll_dir(object(L),LV_DIR_VER);
        return ok(L);
    }
    assert(!strcmp(luaL_checkstring(L, -1), "none"));'''),
        ('static int active_setup(lua_State *L)', '''static int offset_y(lua_State *L) {
    lua_pushinteger(L,lv_obj_get_scroll_y(object(L)));
    return 1;
}
static int active_setup(lua_State *L)'''),
        ('{"active_setup",active_setup}', '{"offset_y",offset_y},{"active_setup",active_setup}')])
    return c

def exercise():
    old=prior.old
    src=once(inspect.getsource(old.exercise),'    if i==1 then','    if i==0 then wait(12);lv.verify_code();wait(4);lv.capture("wifi.ppm") end\n    if i==1 then')
    test=(HERE/'test.lua').read_text()
    lua=extract()['main.lua'].decode()
    test=once(test,'-- NAVIGATION',lua[lua.index('local nav = nav_api.new()'):lua.index('local system_options =')]+
              lua[lua.index('navigation.set_handler(function(action)'):lua.index('-- IDEA confirms')])
    src=once(src,"(out/'test.lua').write_text(src)","(out/'test.lua').write_text(src+'\\n'+test)")
    scope=dict(vars(old),OUT=OUT,extract=extract,test=test)
    exec(src,scope)
    scope['exercise']()

if __name__=='__main__':
    preview=prior.old.preview
    types.FunctionType(preview.test.__code__,dict(vars(preview),bridge=bridge,exercise=exercise,OUT=OUT))()
