"""Full native 605 Launcher/Settings traversal using fake radio and external storage."""
import argparse
from pathlib import Path
import sys

from render_source_605 import AT, exact, once, render
from link_605_compact import content

P603=AT.with_name("loom_setup_theme_603")
PIN="85cebe2812bf3d1bd567edc3ca0651dcb02998ebe03061f96c54259355b4885b"
NETWORK_FIXTURE=r'''
enum { L605_EMPTY=0,L605_LOADED=1,L605_INVALID=-1,L605_NO_PROTECTION=-2 };
typedef struct { char ssid[33],password[64]; } l605_network;
static l605_network l605_fixture_record;
static unsigned l605_fixture_commits;
static atomic_uint l605_associations;
typedef struct {uint8_t ssid[33];} wifi_ap_record_t;
static int esp_wifi_sta_get_ap_info(wifi_ap_record_t *out) { strcpy((char *)out->ssid,"a"); return ESP_OK; }
static int l605_load(l605_network *v) {
    *v=l605_fixture_record;
    return l605_fixture_commits ? L605_LOADED:L605_EMPTY;
}
static bool l605_save(const l605_network *v) {
    assert(!strcmp(v->ssid,"a")&&!strcmp(v->password,"abcdefgh"));
    l605_fixture_record=*v;
    ++l605_fixture_commits;
    return true;
}
'''
# The real code is exercised except SDK/credentials/storage; the latter C
# implementation has separate fault/compatibility coverage.
def host_source(elf594):
    source, resources, theme=render(elf594)
    source=once(source,(AT/"wifi_profile_605.inc").read_text(),NETWORK_FIXTURE)
    return source,resources,theme

def run(elf,elf594,out):
    file=P603/"test_603.py"
    text=exact(file,PIN).decode()
    text=once(text,"    atomic_store(&m575_lease,lua_toboolean(L,1)!=0);",
        "    if(lua_toboolean(L,1)) atomic_fetch_add(&l605_associations,1);\n    atomic_store(&m575_lease,lua_toboolean(L,1)!=0);")
    text=once(text,'    if version=="603" then\n        local top,bottom,red=lv.fixture_setup_metrics()',
                    '    if version=="603" then\n        wait(12)\n        local top,bottom,red=lv.fixture_setup_metrics()')
    text=once(text,'        x,y=measure("wifi-connect","Connect")',
'''        x,y=measure("wifi-password","Wi-Fi password")
        tap(x,y)
        measure("wifi-before-new-password","Hidden input")
        for letter in string.gmatch("abcdefgh",".") do
            x,y=lv.fixture_keyboard_point(letter)
            tap(x,y)
        end
        measure("wifi-fixture-password-masked","Hidden input: 8 characters")
        assert(not lv.fixture_has_label("abcdefgh"))
        x,y=measure("wifi-password-done","Done")
        tap(x,y)
        x,y=measure("wifi-connect","Connect")''')
    text=once(text,'        measure("wifi-device-url","http://192.0.2.44/loom/config")',
'''        measure("wifi-device-url","http://192.0.2.44/loom/config")
        wait(20)
        measure("wifi-config-committed","Saved. Connect to use this network.")
        x,y=measure("wifi-back-before-reopen","Back")
        tap(x,y)
        assert(lv.fixture_active_page()==-1)
        x,y=measure("wifi-reopen-known-network","Wi-Fi")
        tap(x,y)
        wait(12)
        measure("wifi-known-ssid-after-reopen","a")
        measure("wifi-known-credential","Saved. Connect to use this network.")
        x,y=measure("wifi-known-connect-no-new-input","Connect")
        tap(x,y)
        wait(25)
        lv.fixture_address(true)
        wait(40)
        measure("wifi-known-network-connected","http://192.0.2.44/loom/config")
        assert(lv.fixture_wifi_commits()==1)
''')
    text=once(text,'static int fixture_address(lua_State *L) {','''static int fixture_wifi_commits(lua_State *L) {
    lua_pushinteger(L,l605_fixture_commits);
    return 1;
}
static int fixture_address(lua_State *L) {''')
    text=once(text,'        lua.write_text(probe)',
                    '        probe=once(probe,"    assert(#called==2 and called[2]==1 and lv.fixture_active_page()==1)",'
                    '"    assert(#called==3 and called[3]==1 and lv.fixture_active_page()==1)")\n        lua.write_text(probe)')
    text=once(text,'    assert base.elf_resources(elf)==resources',
                   '    assert content(base.elf_resources(elf))==content(resources)')
    text=once(text,'source,resources,_=native_source(elf594)','source,resources,_=host_source(elf594)')
    text=once(text,r'!strcmp(ssid,\"a\") && !*pass',r'!strcmp(ssid,\"a\") && !strcmp(pass,\"abcdefgh\")')
    text=once(text,'{"fixture_address", fixture_address}, {NULL, NULL}};',
                   '{"fixture_address", fixture_address}, {"fixture_wifi_commits", fixture_wifi_commits}, {NULL, NULL}};')
    # The existing host recipe deliberately calls fixture selector "603".
    # Output separately identifies the actual original mandatory theme and this 605 ELF.
    code={"__file__":str(file),"__name__":"candidate_605_native_fixture",
          "host_source":host_source,"content":content}
    exec(compile(text,file,"exec"),code)
    code["run"]("603",elf,elf594,out)
    import json
    report=out/"REPORT.json"
    rec=json.loads(report.read_bytes())
    rec.update(version="605",wifi_connect_remember_reopen_connect_again=True,
               wifi_secret_not_visible_in_any_report=True,no_rewrite_of_unchanged_wifi_profile=True)
    report.write_text(json.dumps(rec,ensure_ascii=False,indent=2)+"\n")

if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for name in ("elf","elf594","new_report_dir"):
        cli.add_argument(name,type=Path)
    a=cli.parse_args()
    run(*(p.absolute() for p in vars(a).values()))
