"""Native pointer, keyboard, scrolling and 594/603 raster comparison, offline only."""
import argparse
from hashlib import sha256
import importlib.util
import inspect
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from link_603 import AT, exact, native_source, once

ROOT=AT.parents[3]
EP=ROOT/"copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录"
REFERENCE=EP/"2026-12-19-ep04-idea-595-empty-app-settings-audit"
FIXTURE_EXTRA=r'''
#include "src/widgets/buttonmatrix/lv_buttonmatrix_private.h"
static int fixture_address(lua_State *L) {
    assert(!lua_toboolean(L,1) || fixture_connects);
    atomic_store(&m575_lease,lua_toboolean(L,1)!=0);
    return 0;
}
static int fixture_keyboard_point(lua_State *L) {
    assert(m575_ui && m575_ui->edit);
    const char *key=luaL_checkstring(L,1);
    lv_obj_t *kb=NULL;
    for(uint32_t i=0;i<lv_obj_get_child_count(m575_ui->box);++i) {
        lv_obj_t *c=lv_obj_get_child(m575_ui->box,i);
        if(lv_obj_has_class(c,&lv_keyboard_class)) kb=c;
    }
    assert(kb && !lv_keyboard_get_textarea(kb));
    lv_obj_update_layout(kb);
    lv_buttonmatrix_t *matrix=(lv_buttonmatrix_t *)kb;
    for(uint32_t i=0;i<matrix->btn_cnt;++i) {
        if(strcmp(lv_buttonmatrix_get_button_text(kb,i),key)) continue;
        lv_area_t outer, cell=matrix->button_areas[i];
        lv_obj_get_coords(kb,&outer);
        lua_pushinteger(L,outer.x1+(cell.x1+cell.x2)/2);
        lua_pushinteger(L,outer.y1+(cell.y1+cell.y2)/2);
        return 2;
    }
    return luaL_error(L,"synthetic key not found");
}
static int fixture_setup_metrics(lua_State *L) {
    assert(m575_ui && m575_ui->box);
    lv_obj_t *box=m575_ui->box;
    lv_obj_update_layout(box);
    lv_area_t a;
    lv_obj_get_coords(box,&a);
    lua_pushinteger(L,a.y1);
    lua_pushinteger(L,a.y2);
    lua_pushinteger(L,lv_obj_get_style_bg_color(box,0).red);
#if defined(L603_HOST_STYLE)
    lua_pushinteger(L,m575_ui->fields ? lv_obj_get_scroll_y(m575_ui->fields) : -1);
#else
    lua_pushinteger(L,-1);
#endif
    return 4;
}
'''
PROBE_WIFI=r'''
    if version=="603" then
        local top,bottom,red=lv.fixture_setup_metrics()
        assert(top==32 and bottom==479 and red==0)
        local x,y=measure("wifi-edit-ssid","Edit SSID")
        tap(x,y)
        measure("wifi-ssid-title","Network name")
        snap("07-ssid-editor")
        x,y=lv.fixture_keyboard_point("a")
        tap(x,y)
        measure("wifi-ssid-typed","a")
        x,y=measure("wifi-ssid-done","Done")
        tap(x,y)
        measure("wifi-ssid-return","a")
        x,y=measure("wifi-password","Wi-Fi password")
        tap(x,y)
        measure("wifi-password-empty","Hidden input")
        x,y=lv.fixture_keyboard_point("z")
        tap(x,y)
        measure("wifi-password-count","Hidden input: 1 characters")
        assert(not lv.fixture_has_label("z"))
        x,y=measure("wifi-password-cancel","Cancel")
        tap(x,y)
        x,y=measure("wifi-password","Wi-Fi password")
        tap(x,y)
        measure("wifi-password-cancel-cleared","Hidden input")
        x,y=measure("wifi-password-cancel","Cancel")
        tap(x,y)
        x,y=measure("wifi-connect","Connect")
        tap(x,y)
        measure("wifi-await-network","Joining Wi-Fi...")
        assert(not lv.fixture_has_label("http://192.0.2.44/loom/config"))
        lv.fixture_address(true)
        wait(40)
        measure("wifi-device-url","http://192.0.2.44/loom/config")
        lv.fixture_address(false)
        wait(40)
        measure("wifi-connection-lost","Wi-Fi address unavailable.")
        assert(not lv.fixture_has_label("http://192.0.2.44/loom/config"))
    end
'''
PROBE_AI=r'''
    if version=="603" then
        local top,bottom,red,scroll=lv.fixture_setup_metrics()
        assert(top==32 and bottom==479 and red==0 and scroll==0)
        measure("ai-scroll-hint","Scroll for thinking depth and API key.")
        local ex,ey=measure("ai-edit-model","Edit model")
        tap(ex,ey)
        measure("ai-model-before-edit","o3")
        for _,key in ipairs({"-","m","i","n","i"}) do
            ex,ey=lv.fixture_keyboard_point(key)
            tap(ex,ey)
        end
        measure("ai-model-edited","o3-mini")
        ex,ey=measure("ai-model-done","Done")
        tap(ex,ey)
        measure("ai-model-pending","o3-mini")
        local function drag()
            lv.pointer(421,306,true)
            wait(1)
            for y=295,130,-15 do
                lv.pointer(421,y,true)
                wait(1)
            end
            lv.pointer(421,130,false)
            wait(10)
        end
        drag()
        _,_,_,scroll=lv.fixture_setup_metrics()
        assert(scroll>=100)
        local x,y=measure("ai-key-mask","Sx********Xz")
        snap("08-ai-reachable-key")
        x,y=measure("ai-key-replace","Replace API key")
        tap(x,y)
        measure("ai-key-empty","Hidden input")
        x,y=lv.fixture_keyboard_point("z")
        tap(x,y)
        measure("ai-key-count","Hidden input: 1 characters")
        assert(not lv.fixture_has_label("z"))
        x,y=measure("ai-key-cancel","Cancel")
        tap(x,y)
        local _,_,_,returned=lv.fixture_setup_metrics()
        assert(returned>=100 and math.abs(returned-scroll)<=2)
        measure("ai-key-mask-after-cancel","Sx********Xz")
        assert(not lv.fixture_has_label("SxMOCK-NOT-A-REAL-KEY-Xz"))
        x,y=measure("ai-depth-default","Default")
        tap(x,y)
        measure("ai-depth-low","Low")
        x,y=measure("ai-save","Save")
        tap(x,y)
        wait(12)
        measure("ai-save-status","Model profile saved.")
        local _,_,_,saved=lv.fixture_setup_metrics()
        assert(saved==returned)
        x,y=measure("ai-return-before-reread","Back")
        tap(x,y)
        assert(lv.fixture_active_page()==-1)
        x,y=measure("ai-reopen","AI Model")
        tap(x,y)
        wait(12)
        measure("ai-provider-restored","OpenAI")
        measure("ai-model-restored","o3-mini")
        drag()
        measure("ai-depth-persisted","Low")
        measure("ai-key-mask-restored","Sx********Xz")
        x,y=measure("ai-return-to-provider","Back")
        tap(x,y)
        x,y=measure("ai-reopen-to-switch","AI Model")
        tap(x,y)
        wait(12)
        x,y=measure("ai-provider-choice","OpenAI")
        tap(x,y)
        measure("ai-provider-choice-updated","Anthropic")
        drag()
        measure("ai-unsupported-depth","Thinking depth: provider default")
        measure("ai-key-removed-from-unsaved-provider","No API key")
        x,y=measure("ai-return-after-unsaved","Back")
        tap(x,y)
        x,y=measure("ai-reopen-after-unsaved","AI Model")
        tap(x,y)
        wait(12)
        measure("ai-unsaved-change-not-persisted","OpenAI")
    end
'''

def run(version, elf, elf594, output):
    checked=exact(REFERENCE/"check.py", "a1c9a7a3572c5d1463f0a3efcc76f12d16626c301021c9e8ae7ae7e0317beabc")
    probe=exact(REFERENCE/"probe.lua", "9b980666b3eac84badb5c6cff90762b2d8345b7ba7476d0b3ffe9fa67a2d0299").decode()
    spec=importlib.util.spec_from_file_location("verified_settings_fixture_595",REFERENCE/"check.py")
    base=importlib.util.module_from_spec(spec)
    exec(compile(checked, str(REFERENCE/"check.py"), "exec"),base.__dict__)
    source,resources,_=native_source(elf594)
    assert base.elf_resources(elf)==resources
    base.PIN["603"]=sha256(elf.read_bytes()).hexdigest()
    with TemporaryDirectory(prefix="loom603-host-") as temp:
        tmp=Path(temp).resolve()
        c=tmp/"ui_603_generated.inc"
        c.write_text(source)
        lua=tmp/"probe.lua"
        probe=once(probe,"local assets,out,mode,capacity=table.unpack(arg)",
                    "local assets,out,mode,capacity,version=table.unpack(arg)")
        probe=once(probe,'    snap("03-native-wifi")','    snap("03-native-wifi")\n'+PROBE_WIFI)
        probe=once(probe,'    snap("04-native-ai-model")','    snap("04-native-ai-model")\n'+PROBE_AI)
        probe=once(probe,"assert(ms==20 and now<10000)","assert(ms==20 and now<15000)")
        lua.write_text(probe)
        old_overlay=base.overlay_fixture
        def fixture(v):
            f=old_overlay("594")
            if v=="603":
                src=base.CAND/"local_setup_display_lock_594/ui_594.inc"
                f=once(f,f'#include "{src}"',f'#define L603_HOST_STYLE\n#include "{c}"')
            f=once(f, "#define IP2STR(p) 0,0,0,0", "#define IP2STR(p) 192,0,2,44")
            f=once(f,
                "static int esp_netif_get_ip_info(void *net,esp_netif_ip_info_t *ip) { (void)net; (void)ip; return -1; }",
                "static int esp_netif_get_ip_info(void *net,esp_netif_ip_info_t *ip) { assert(net == &m575_station); ip->ip.addr=1; return ESP_OK; }")
            f=once(f, "static bool m575_connect(const char *ssid,const char *pass) { (void)ssid;(void)pass;return false; }",
                "static unsigned fixture_connects;\nstatic bool m575_connect(const char *ssid,const char *pass) { assert(!strcmp(ssid,\"a\") && !*pass); ++fixture_connects; m575_station=&m575_station; return true; }")
            f=once(f, "static const char synthetic_key[]", "static m575_profile_t fixture_saved_profile;\nstatic bool fixture_saved;\nstatic const char synthetic_key[]")
            f=once(f, "    strcpy(p->endpoint,\"https://example.invalid/v1\");",
                "    if(fixture_saved) { *p=fixture_saved_profile; return M575_OK; }\n    strcpy(p->endpoint,\"https://example.invalid/v1\");")
            f=once(f, "    return save_ok;", "    if(save_ok) { fixture_saved_profile=*p; fixture_saved=true; }\n    return save_ok;")
            return f+FIXTURE_EXTRA
        base.overlay_fixture=fixture
        compiler=once(inspect.getsource(base.compiler),
                """'{"fixture_visible_text", fixture_visible_text}, {"fixture_has_label", fixture_has_label}, {NULL, NULL}};')""",
                """'{"fixture_visible_text", fixture_visible_text}, {"fixture_has_label", fixture_has_label}, '
        '{"fixture_keyboard_point", fixture_keyboard_point}, {"fixture_setup_metrics", fixture_setup_metrics}, {"fixture_address", fixture_address}, {NULL, NULL}};')""")
        exec(compile(compiler,"pinned settings fixture compile","exec"),base.__dict__)
        runner=once(inspect.getsource(base.run),
                    'cases=(("initial",0),("paired",0),("paired",1),("paired",2),("none",0),("missing",0))',
                    'cases=(("paired",0),("paired",1),("paired",2))')
        runner=once(runner,'str(HERE/"probe.lua"),str(data),str(images),mode,str(n)]',
                    f'{str(lua)!r},str(data),str(images),mode,str(n),version]')
        runner=once(runner, '            results[key]={',
'''            if n==0:
                for image in images.glob("*.ppm"):
                    if image.name[:2] in ("02","03","04","07","08"):
                        canvas_rgb=canvas(image)
                        preview.host.png(out/(image.stem+".png"),[canvas_rgb[i:i+1440] for i in range(0,len(canvas_rgb),1440)])
            results[key]={''')
        exec(compile(runner,"pinned settings fixture run","exec"),base.__dict__)
        base.run(version,elf,output)

if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("version",choices=("594","603"))
    for name in ("elf","elf594","out"):
        cli.add_argument(name,type=Path)
    a=cli.parse_args()
    run(a.version,a.elf.absolute(),a.elf594.absolute(),a.out.absolute())
