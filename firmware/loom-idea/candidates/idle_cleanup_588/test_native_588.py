"""Run real host LVGL and Lua; only hardware/RTOS and provider input are synthetic."""
import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from link_588 import BASE_ELF_SHA, elf_resources, exact
from runtime_588 import once

AT = Path(__file__).resolve().parent
BASE = AT.with_name("local_onboarding_575")
PREVIOUS = AT.with_name("model_no_selftest_587")
sys.path.insert(0, str(AT.with_name("idea_sta_budget_571")))
import budget_detail
sys.path.pop(0)


def fixture():
    native = (PREVIOUS/"native_model_fixture.c").read_text()
    native = once(native, '#include "lauxlib.h"', '#include "lauxlib.h"\n#include "lualib.h"\n#include <stdarg.h>')
    native = once(native, '#include "ui_587.inc"', '''#ifdef LEGACY_587
#include "ui_587.inc"
#else
#include "ui_588.inc"
#endif''')
    native = once(native, '''#define IP2STR(p) 0,0,0,0
static int esp_netif_get_ip_info(void *net,esp_netif_ip_info_t *ip) { (void)net; (void)ip; return -1; }''',
                  '''#define IP2STR(p) 192,0,2,(int)((p)->addr)
static unsigned ip_value, ip_reads, url_writes, form_deletes;
static bool ip_success=true;
static int esp_netif_get_ip_info(void *net,esp_netif_ip_info_t *ip) {
    assert(net==&ip_value); ++ip_reads;
    ip->ip.addr=ip_value;
    return ip_success ? ESP_OK : -1;
}
static void track_fmt(lv_obj_t *label,const char *fmt,...) {
    char buffer[128]; va_list args;
    va_start(args,fmt);
    int len=vsnprintf(buffer,sizeof buffer,fmt,args);
    va_end(args);
    assert(len>=0 && (size_t)len<sizeof buffer);
    if(!strncmp(fmt,"http://",7)) ++url_writes;
    lv_label_set_text(label,buffer);
}
#define lv_label_set_text_fmt track_fmt''')

    native = once(native, "int main(void) {", '''static void deleted(lv_event_t *e) { (void)e; ++form_deletes; }
static void watch_form(void) {
    lv_obj_t *box=m575_ui->box;
    form_deletes=0;
    for(uint32_t i=0;i<lv_obj_get_child_count(box);i++)
        lv_obj_add_event_cb(lv_obj_get_child(box,i),deleted,LV_EVENT_DELETE,NULL);
}
static void wifi(lua_State *L) {
    ip_value=10; m575_station=&ip_value;
    atomic_store(&m575_lease,true);
    lua_settop(L,0); lua_pushinteger(L,M575_WIFI);
    assert(m575_lua_settings(L)==1 && lua_toboolean(L,-1));
    message("http://192.0.2.10/loom/config");
    assert(url_writes==1 && ip_reads==1);
    unsigned first=ip_reads, old=url_writes;
    tick(3500);
    unsigned unchanged=url_writes-old;
    assert(ip_reads-first==5);
#ifdef LEGACY_587
    assert(unchanged==5);
#else
    assert(unchanged==0);
#endif
    printf("COUNT wifi_unchanged_url_writes %u\\n",unchanged);
    printf("COUNT wifi_unchanged_polls %u\\n",ip_reads-first);
    ip_value=11; tick(700); message("http://192.0.2.11/loom/config");
    atomic_store(&m575_lease,false); tick(700);
#ifndef LEGACY_587
    message("Wi-Fi address unavailable."); assert(!label_with(m575_ui->box,"http://"));
#endif
    atomic_store(&m575_lease,true); tick(700); message("http://192.0.2.11/loom/config");
    ip_success=false; tick(700);
#ifndef LEGACY_587
    message("Wi-Fi address unavailable.");
#endif
    ip_success=true; ip_value=12; tick(700); message("http://192.0.2.12/loom/config");
    ip_value=0; tick(700);
#ifndef LEGACY_587
    message("Wi-Fi address unavailable.");
#endif
    ip_value=12; tick(700); message("http://192.0.2.12/loom/config");
    click("Edit SSID"); assert(m575_ui->edit==M575_SSID && !m575_ui->status);
    click("Cancel"); message("http://192.0.2.12/loom/config");
    click("Back"); assert(!m575_ui);
    lua_settop(L,0); lua_pushinteger(L,M575_WIFI);
    assert(m575_lua_settings(L)==1 && lua_toboolean(L,-1));
    message("http://192.0.2.12/loom/config"); click("Back");
    puts("native LVGL: first lease, IP change, loss, reconnect, zero/read failure, edit and reopen");
}
int main(int argc,char **argv) {
    if(argc==4) {
        lua_State *S=luaL_newstate(); assert(S);
        luaL_openlibs(S);
        assert(luaL_loadfile(S,argv[1])==LUA_OK);
        lua_pushstring(S,argv[2]); lua_pushstring(S,argv[3]);
        if(lua_pcall(S,2,0,0)!=LUA_OK) {
            fprintf(stderr,"%s\\n",lua_tostring(S,-1)); return 1;
        }
        lua_close(S); return 0;
    }''')
    native = once(native, '''    work(); tick(150); message("saved"); assert(saves==1);
    save_ok=false;''', '''    watch_form();
    m575_profile_t before_form=m575_ui->form;
    work(); tick(150); message("saved"); assert(saves==1);
    assert(!memcmp(&before_form,&m575_ui->form,sizeof before_form));
    assert(label_with(m575_ui->box,"Sx********Xz") && !label_with(m575_ui->box,synthetic_key));
#ifdef LEGACY_587
    assert(form_deletes>0);
#else
    assert(form_deletes==0);
#endif
    printf("COUNT save_success_widgets_deleted %u\\n",form_deletes);
    save_ok=false;
    click("Save"); watch_form(); work(); tick(150);
    message("Could not save");
    assert(!memcmp(&before_form,&m575_ui->form,sizeof before_form));
    assert(label_with(m575_ui->box,"Sx********Xz") && !label_with(m575_ui->box,synthetic_key));
#ifndef LEGACY_587
    assert(form_deletes==0);
#endif
    printf("COUNT save_failure_widgets_deleted %u\\n",form_deletes);''')
    native = once(native, "saves==2 && !m575_ui", "saves==3 && !m575_ui")
    native = once(native, "    assert(!saves || saves==2);", "    assert(saves==3);\n    wifi(L);")
    return native


def run(old_elf, new_elf, report):
    exact(old_elf, BASE_ELF_SHA)
    old, *_ = elf_resources(old_elf)
    new, *_ = elf_resources(new_elf)
    p = budget_detail.load_probe()
    t, _, _ = p.old.b562.native_base()
    base, _, _ = t["overlay"].patches()
    vendor = base/"vendor/loom_frozen_components"
    lvgl, lua = vendor/"lvgl__lvgl", vendor/"georgik__lua"
    stk, = re.findall(r"^#define CONFIG_LUA_MAXSTACK ([1-9][0-9]*)$",
                      (base/"build/config/sdkconfig.h").read_text(), re.M)
    flags = ("/usr/bin/clang", "-std=c11", "-O0", "-DLV_CONF_SKIP=1", "-DLV_COLOR_DEPTH=16",
             "-DLV_DPI_DEF=130", "-DLV_MEM_SIZE=1048576", "-DLV_USE_THEME_DEFAULT=1", "-DMAKE_LIB",
             f"-DCONFIG_LUA_MAXSTACK={stk}", "-I", str(lvgl), "-I", str(lua/"lua"), "-I",
             str(lua/"include"), "-I", str(BASE), "-I", str(PREVIOUS), "-I", str(AT))
    commands = list(sorted((lvgl/"src").rglob("*.c"))) + [lua/"lua/onelua.c"]
    result = {}
    with TemporaryDirectory(prefix="loom588-native-lvgl-lua-") as tmp:
        work = Path(tmp)
        source = work/"fixture.c"
        source.write_text(fixture())
        def compile_one(pair):
            index, path = pair
            obj = work/f"{index}.o"
            subprocess.run([*flags, "-c", str(path), "-o", obj], timeout=30, check=True)
            return obj
        with ThreadPoolExecutor(max_workers=6) as pool:
            objects = list(pool.map(compile_one, enumerate(commands)))
        for version, assets in (("587", old), ("588", new)):
            asset_root = work/version
            for name, raw in assets.items():
                to = asset_root/name
                to.parent.mkdir(parents=True, exist_ok=True)
                to.write_bytes(raw)
            obj, executable = work/f"fixture-{version}.o", work/f"fixture-{version}"
            legacy = ["-DLEGACY_587=1"] if version == "587" else []
            subprocess.run([*flags, *legacy, "-c", source, "-o", obj], timeout=30, check=True)
            subprocess.run(["/usr/bin/clang", *objects, obj, "-o", executable], timeout=30, check=True)
            outputs = [subprocess.check_output([str(executable), *args], text=True, timeout=10)
                       for args in ([], [str(AT/"test_runtime_588.lua"), str(asset_root), version])]
            result[version] = {
                "counts": {key: int(n) for out in outputs for key, n in
                           re.findall(r"^COUNT (\S+) (\d+)$", out, re.M)},
                "host_fixture_output": "".join(outputs).splitlines(),
            }
    assert result["587"]["counts"].keys() == result["588"]["counts"].keys()
    report.write_text(json.dumps(result, indent=2)+"\n")
    print(json.dumps(result, indent=2))

if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("sealed_587_elf", "candidate_588_elf", "new_report"):
        cli.add_argument(name, type=Path)
    a = cli.parse_args()
    if a.new_report.exists():
        cli.error("fresh report required")
    run(*a.__dict__.values())
