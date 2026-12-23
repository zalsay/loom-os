"""Regression: drive the uploaded Reef HTTP package with exports read from each linked image."""
import tempfile, subprocess, zlib, json, inspect
from build_retry import original_extract, HERE, OUT, BASE, exports, extract, sys, Path, sha256
archive=BASE.parent
reef_dir=archive/'2026-12-20-ep04-idea-649-reef'
upload=archive/'2026-12-20-ep04-idea-651-install-650'
sys.path.append(str(reef_dir))
import fixture

def bridge(work):
    file=fixture.bridge(work)
    c=file.read_text()
    start=c.index('static void release_data')
    finish=c.index('    lv_obj_set_pos(o,option',start)
    adapter=r"""
typedef struct { int w,h; } lua_lvgl_opts_t;
typedef struct { void *data; size_t data_size; int data_width, data_height; } lua_lvgl_obj_record_t;
#define MALLOC_CAP_SPIRAM 1
#define MALLOC_CAP_8BIT 2
static size_t live_bytes, peak;
static void *heap_caps_calloc(size_t n,size_t size,int caps) {
    assert(caps==3 && n==1);
    live_bytes+=size;
    if(live_bytes>peak)peak=live_bytes;
    return calloc(n,size);
}
static const char *lua_lvgl_get_opt_string_field(lua_State *L,int index,const char *field){
    lua_getfield(L,index,field);
    const char *s=luaL_optstring(L,-1,NULL);
    lua_pop(L,1);
    return s;
}
#include "canvas.inc"
static void release_data(lv_event_t *e){
    lua_lvgl_obj_record_t *record=lv_event_get_user_data(e);
    assert(live_bytes>=record->data_size);
    live_bytes-=record->data_size;
    free(record->data);
    free(record);
}
static int memory(lua_State *L){
    lua_pushinteger(L,live_bytes); lua_pushinteger(L,peak); return 2;
}
static int canvas(lua_State *L) {
    lua_lvgl_opts_t opts={option(L,"w",0),option(L,"h",0)};
    lv_color_format_t cf=canvas652_format(L,&opts);
    lv_obj_t *o=lv_canvas_create(object(L));
    lua_lvgl_obj_record_t *record=calloc(1,sizeof(*record));
    assert(record && canvas652_attach(o,record,opts.w,opts.h,cf));
    lv_obj_add_event_cb(o,release_data,LV_EVENT_DELETE,record);
"""
    c=c[:start]+adapter+c[finish:]
    c=c.replace('{"canvas",canvas}', '{"memory",memory},{"canvas",canvas}')
    file.write_text(c)
    (file.parent/'canvas.inc').write_bytes((HERE.with_name('app_canvas_652')/'canvas.inc').read_bytes())
    return file

def compile_host():
    src=inspect.getsource(fixture.preview.test).replace("'-DLV_MEM_SIZE=1048576'", "'-DLV_MEM_SIZE=2097152','-DLV_USE_CANVAS=1'")
    scope=dict(vars(fixture.preview),OUT=OUT,bridge=bridge,exercise=lambda:None)
    exec(src,scope)
    scope['test']()

def run(version):
    binary=OUT.with_name('loom'+str(version))
    app=(binary/'loom_app.bin').read_bytes()
    allowed=exports(binary/f'{version}.elf',app)
    assert len(allowed)==(4 if version==650 else 5)
    print('Linked exports:',version,allowed,flush=True)
    package=(upload/'org.loom-os.reef.http.json').read_bytes()
    assert sha256(package).hexdigest()==json.loads((upload/'org.loom-os.reef.http.response.json').read_bytes())['sha256']
    modules=original_extract() if version==650 else extract()
    assert zlib.decompress((binary/'loom_system.bin').read_bytes(),-15)==b''.join(modules.values())
    with tempfile.TemporaryDirectory() as td:
        p=Path(td)
        for k,v in modules.items():
            path=p/k
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(v)
        for item in json.loads(package)['files']:
            path=p/'demo'/item['path']
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(item['content'])
        test=(reef_dir/'reef_test.lua').read_text().replace('Drift Reef','Reef HTTP').replace('org.loom-os.reef','org.loom-os.reef.http')
        test=test.replace('package.loaded.lvgl=lv','\n'.join('lv.'+k+'=nil' for k in ('canvas','label','button','container') if k not in allowed)+'\npackage.loaded.lvgl=lv')
        if version==650:
            test=test.split('\nopen()\n')[0]+"""
local ok,err=app.launch(record.id)
assert(not ok and err.code=="E_CRASH" and err.detail.cause:find("canvas"))
print("PASS 650 reproduced",err.detail.cause)
"""
        else:
            test=test.replace('PASS 647','PASS 654').replace('step(30)\nopen()', 'step(30)\nassert(lv.memory()==0)\nopen()')
            test+="""
local live,peak=lv.memory()
assert(live==0 and peak>=480*420*2)
print('PASS all canvas buffers released, peak bytes',peak)
"""
        (p/'test.lua').write_text(test)
        subprocess.run([OUT/'preview/fixture',p/'test.lua',p],cwd=p,timeout=45,check=True)
        for f in p.glob('*.ppm'):
            (OUT/(f.stem+'.png')).write_bytes(fixture.preview.png(f))
if __name__=='__main__':
    compile_host()
    run(650)
    run(654)
