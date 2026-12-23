"""Real HTTP dispatcher, JSON decoder and packed Lua installation flow; fake STA."""
import inspect, json, shutil, subprocess, tempfile, zlib
from build_upload import HERE, BASE, OUT, extract, once, patch, route, voice, Path
import test_http

def harness(c):
    c = test_http.harness(c)
    for a,b in [
        ('regs[5];','regs[6];'), ('max_uri_handlers==5','max_uri_handlers==6'),
        ('count<5','count<6'), ('count==5','count==6'),
        ('count<3?"/loom/config":"/loom/apps/*"', 'count<3?"/loom/config":count<5?"/loom/apps/*":"/loom/upload"'),
        ('const char *content_type;', 'const char *content_type, *code;'),
        ('    assert(!strcmp(name,"Content-Type")', '''    if (!strcmp(name,"X-Loom-Code")) {
        if (!r->code || strlen(r->code)>=len) return ESP_FAIL;
        strcpy(buf,r->code); return ESP_OK;
    }
    assert(!strcmp(name,"Content-Type")'''),
        ('    check_apps();','    check_apps();\n    check_uploads();')]:
        c = once(c,a,b)
    return c

def test(d):
    m = extract()
    assert zlib.decompress((OUT/'loom_system.bin').read_bytes(), -15)==b''.join(m.values())
    for k,v in m.items():
        path = d/k
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(v)
    for f in ('test_bridge.inc','test.lua','example/main.lua'):
        (d/f).parent.mkdir(exist_ok=True)
        shutil.copyfile(test_http.HERE/f,d/f)
    (d/'manifest.lua').write_text('return '+test_http.lua_value(json.loads((test_http.HERE/'example/manifest.json').read_text())))
    shutil.copyfile(BASE.with_name('2026-12-20-ep04-idea-643-http-service')/'org.example.counter.json',d/'counter.json')
    for f in ('test_upload.inc','inbox_test.lua'):
        shutil.copyfile(HERE/f,d/f)
    patch(d/'test_bridge.inc', [
        ('static uint32_t stale;', '''static uint32_t stale;
static upload647 *late647;
static int mkdir_host(lua_State *L) {
    lua_pushboolean(L, mkdir(luaL_checkstring(L,1),0700)==0);
    return 1;
}'''),
        ('    if(!strcmp(mode,"timeout")) {', '''    if(!strcmp(mode,"late")) {
        if (!late647) late647=upload647_take();
        return;
    }
    if(!strcmp(mode,"timeout")) {'''),
        ('count==5','count==6')])
    with (d/'test_bridge.inc').open('a') as f: f.write('\n#include "test_upload.inc"\n')
    patch(d/'test_upload.inc',[('    luaL_openlibs(vm);','    luaL_openlibs(vm);\n    lua_register(vm,"mkdir_host",mkdir_host);')])
    src=inspect.getsource(test_http.test_form.test).split('    subprocess.run(')[0]
    src=src.replace("list('pumerrk')","list('cpumerrk')").replace("list('sumrrktv')","list('csumrrktv')")
    src=once(src,'raw.decode(),re.S','raw.decode().split(\'<section id="upload">\')[0],re.S')
    src=once(src,"(d/'http.c').write_text(c)","(d/'http.c').write_text(harness(c))")
    scope=dict(vars(test_http.test_form),route=route,OUT=OUT,harness=harness)
    exec(src,scope)
    scope['test'](d)
    deps=HERE.parents[1]/'.deps/display-build-496-stable-display'
    vendor=deps/'vendor/loom_frozen_components'
    lua=vendor/'georgik__lua'
    cj=vendor/'espressif__cjson/cJSON'
    (d/'esp_err.h').write_text('typedef int esp_err_t;\n')
    (d/'cap_lua.h').write_text('static int cap_lua_register_module(const char *n, lua_CFunction f){return 0;}\n')
    js=deps/'third-party/esp-claw/components/lua_modules/lua_module_json/src/lua_module_json.c'
    subprocess.run(['clang','-std=gnu11','-g','-I',voice.FORM,'-I',lua/'lua','-I',lua/'include',
        '-I',cj,'-I.', '-DMAKE_LIB','-DCONFIG_LUA_MAXSTACK=1000000','-fsanitize=address,undefined',
        'http.c',lua/'lua/onelua.c',cj/'cJSON.c',js,'-o','http'],cwd=d,check=True)
    subprocess.run([d/'http'],cwd=d,check=True,timeout=20)

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp: test(Path(tmp))
