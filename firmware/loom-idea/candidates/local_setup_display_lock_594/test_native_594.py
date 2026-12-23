"""Test 594 with actual host LVGL and embedded Launcher Lua, synthetic display and Wi-Fi boundaries."""
from argparse import ArgumentParser
from pathlib import Path

from link_594 import PREV, exact
from runtime_588 import once

AT=Path(__file__).resolve().parent
PREV_TEST="a5c142a2c96426e75be411a33ea15746d9d50b36a9417d418a5c73cdcfda822d"

def guard_fixture(c):
    c=once(c,"static struct { bool admitted; } s_resident_launcher={true};",
'''typedef void *display_service_session_handle_t;
static struct { bool admitted; display_service_session_handle_t display; } s_resident_launcher={true};
static bool permit_lock=true,lock_held=false,display_available=true;
static int owner_id;
static unsigned lock_calls,unlocks,root_adds;
static lv_display_t *owner_display;
static int display_service_session_lock(display_service_session_handle_t d) {
    assert(d==&owner_id && !lock_held); ++lock_calls;
    if(!permit_lock) return -1;
    lock_held=true;
    return 0;
}
static void display_service_session_unlock(display_service_session_handle_t d) {
    assert(d==&owner_id && lock_held);
    lock_held=false; ++unlocks;
}
static lv_display_t *display_service_session_display(display_service_session_handle_t d) {
    assert(d==&owner_id && lock_held);
    return display_available?owner_display:NULL;
}
static lv_obj_t *add_top(lv_obj_t *parent) {
    assert(lock_held && owner_display && parent==lv_display_get_layer_top(owner_display));
    ++root_adds;
    return lv_obj_create(parent);
}''')
    c=once(c,"static void *m575_private(size_t n) { return calloc(1,n); }",
             "static bool permit_alloc=true;\nstatic void *m575_private(size_t n) { return permit_alloc?calloc(1,n):NULL; }")
    c=once(c,"static bool m575_connect(const char *ssid,const char *pass) { (void)ssid;(void)pass;return false; }",
             "static unsigned connect_calls;\nstatic bool m575_connect(const char *ssid,const char *pass) { (void)ssid; (void)pass; ++connect_calls;return false; }")
    c=once(c,'''#ifdef LEGACY_587
#include "ui_587.inc"
#else
#include "ui_588.inc"
#endif''',f'''#define lv_obj_create add_top
#include "{AT/"ui_594.inc"}"
#undef lv_obj_create''')
    c=once(c,"static void wifi(lua_State *L) {",'''static lv_display_t *fixture_display(void) {
    lv_init();
    lv_display_t *d=lv_display_create(480,480);
    lv_display_set_color_format(d,LV_COLOR_FORMAT_RGB565);
    lv_display_set_buffers(d,pixels,NULL,sizeof pixels,LV_DISPLAY_RENDER_MODE_FULL);
    lv_display_set_flush_cb(d,flush);
    owner_display=d;
    s_resident_launcher.display=&owner_id;
    return d;
}
static bool open_page(lua_State *L,lua_Integer kind) {
    lua_settop(L,0); lua_pushinteger(L,kind);
    assert(m575_lua_settings(L)==1 && !lock_held);
    return lua_toboolean(L,-1);
}
static int check_setup(lua_State *L) {
    assert(m575_ui && m575_ui->page==M575_WIFI && !lock_held);
    assert(lv_obj_get_parent(m575_ui->box)==lv_display_get_layer_top(owner_display));
    assert(label_with(m575_ui->box,"Back") && !ip_reads && !connect_calls && root_adds==1);
    click("Back"); assert(!m575_ui && !lock_held);
    lua_pushboolean(L,true);
    return 1;
}
static void cold_setup_guard(lua_State *L) {
    unsigned start=unlocks;
    assert(!atomic_load(&m575_lease) && !m575_station);
    permit_lock=false;
    assert(!open_page(L,M575_WIFI) && lock_calls==1 && unlocks==start && !root_adds && !m575_ui);
    permit_lock=true; display_available=false;
    assert(!open_page(L,M575_WIFI) && unlocks==start+1 && !root_adds && !m575_ui);
    display_available=true; permit_alloc=false;
    assert(!open_page(L,M575_WIFI) && unlocks==start+2 && !root_adds && !m575_ui);
    permit_alloc=true;
    assert(open_page(L,M575_WIFI) && unlocks==start+3 && root_adds==1);
    assert(label_with(m575_ui->box,"Wi-Fi setup") && label_with(m575_ui->box,"Connect"));
    tick(1400); assert(!ip_reads && !connect_calls && !lock_held);
    assert(!open_page(L,M575_WIFI) && unlocks==start+4 && root_adds==1);
    click("Back"); assert(!m575_ui && !lock_held);
    printf("COUNT cold_wifi_lock_acquire_and_release %u\\n",unlocks-start);
    puts("native LVGL: cold Wi-Fi setup renders on the bound layer, no network start or address read before Connect; busy/unavailable display and allocation failure leave no overlay");
}
static void wifi(lua_State *L) {''')
    c=once(c,'''    if(argc==4) {
        lua_State *S=luaL_newstate(); assert(S);
        luaL_openlibs(S);''','''    if(argc==4) {
        fixture_display();
        lua_State *S=luaL_newstate(); assert(S);
        luaL_openlibs(S);
        lua_pushcfunction(S,m575_lua_settings); lua_setglobal(S,"fixture_open_local_setup");
        lua_pushcfunction(S,check_setup); lua_setglobal(S,"fixture_check_local_setup");''')
    c=once(c,'''    lv_init();
    lv_display_t *d=lv_display_create(480,480);
    lv_display_set_color_format(d,LV_COLOR_FORMAT_RGB565);
    lv_display_set_buffers(d,pixels,NULL,sizeof pixels,LV_DISPLAY_RENDER_MODE_FULL);
    lv_display_set_flush_cb(d,flush);
    lua_State *L=luaL_newstate(); assert(L);''','''    fixture_display();
    lua_State *L=luaL_newstate(); assert(L);
    cold_setup_guard(L);''')
    return c

def test(old_587,elf594,report):
    testpath=PREV/"test_native_588.py"
    script=exact(testpath,PREV_TEST).decode()
    script=once(script,"for version, assets in ((\"587\", old), (\"588\", new)):",
                'for version, assets in (("588", new),):')
    script=once(script,'str(AT/"test_runtime_588.lua")',repr(str(AT/"test_launcher_594.lua")))
    script=once(script,'    assert result["587"]["counts"].keys() == result["588"]["counts"].keys()',
                '''    result["594"]=result.pop("588")
    assert result["594"]["counts"]["cold_wifi_lock_acquire_and_release"] == 4
    assert any("actual launcher called native Wi-Fi" in line for line in result["594"]["host_fixture_output"])''')
    ns=dict(__name__="native_layout_594",__file__=str(testpath))
    exec(compile(script,testpath,"exec"),ns)
    previous=ns["fixture"]
    ns["fixture"]=lambda:guard_fixture(previous())
    ns["run"](old_587,elf594,report)

if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for name in ("sealed_587_elf","candidate_594_elf","new_report"):
        cli.add_argument(name,type=Path)
    a=cli.parse_args()
    if a.new_report.exists(): cli.error("fresh report required")
    test(a.sealed_587_elf,a.candidate_594_elf,a.new_report)
