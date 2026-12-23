"""Drive 654 and 656 with identical sampled input, including the shell gesture layer."""
import os, json, inspect, types, subprocess, tempfile, zlib
from pathlib import Path
from build_swipe import DS, STABLE, HERE, OUT, BASE, extract, touch_source, once
import test_canvas as reef

def routine(src, name):
    start=src.index(name)
    return src[start:src.index('\n}',start)+2]+'\n'

def bridge(work):
    c=reef.bridge(work)
    header=(DS/'display_service_internal.h').read_text()
    funcs=''.join(line+'\n' for line in header.splitlines() if line.startswith('#define DISPLAY_SERVICE_EXIT_GESTURE_'))
    funcs+=routine((DS/'display_service.c').read_text(),'bool display_service_process_exit_gesture_internal(')
    for fixed,name in [(False,'reader654'),(True,'reader656')]:
        fn='display_service_lvgl_touch_read'
        funcs+=routine(touch_source(fixed),'static esp_err_t '+fn).replace(fn,name)
    adapter=(STABLE/'components/esp_lvgl_present/src/input/esp_lv_adapter_input_touch.c').read_text()
    funcs+=adapter[adapter.index('typedef struct {'):adapter.index('lv_indev_t *esp_lv_adapter_register_touch')]
    (c.parent/'touch_functions.inc').write_text(funcs)
    src=c.read_text()
    c.write_text(once(src,routine(src,'static void read_pointer('),(HERE/'input_fixture.inc').read_text()))
    return c

def run_reef(stock):
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)
        modules=extract()
        assert zlib.decompress(((BASE if stock else OUT)/'loom_system.bin').read_bytes(),-15)==b''.join(modules.values())
        for k,v in modules.items():
            path=p/k
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(v)
        pkg=json.loads((reef.upload/'org.loom-os.reef.http.json').read_bytes())
        for f in pkg['files']:
            path=p/'demo'/f['path']
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(f['content'])
        script=(reef.reef_dir/'reef_test.lua').read_text().split('\nopen()\n')[0]
        script=script.replace('Drift Reef','Reef HTTP').replace('org.loom-os.reef','org.loom-os.reef.http')
        script+='\nlocal stock='+str(stock).lower()+'\n'+(HERE/'traces.lua').read_text()
        (p/'test.lua').write_text(script)
        env=dict(os.environ)
        env.pop('STOCK654',None)
        if stock: env['STOCK654']='1'
        subprocess.run([OUT/'preview/fixture',p/'test.lua',p],cwd=p,check=True,env=env)
        for f in p.glob('*.ppm'):
            (OUT/(f.stem+'.png')).write_bytes(reef.fixture.preview.png(f))

if __name__=='__main__':
    types.FunctionType(reef.compile_host.__code__,dict(vars(reef),bridge=bridge,OUT=OUT))()
    run_reef(True)
    run_reef(False)
    old=reef.fixture.old
    types.FunctionType(old.exercise.__code__,dict(vars(old),OUT=OUT,extract=extract))()
