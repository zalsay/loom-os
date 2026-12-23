"""660: route the foreground grip before the shell, with USB-only diagnostics."""
from pathlib import Path
import inspect, json, sys, types, shutil
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.with_name('grip_658')))
import build_grip as old
from build_grip import prior, once, assets, extract
OUT=old.OUT.with_name('loom660')
BASE=old.BASE.with_name('2026-12-20-ep04-idea-658-grip')

def touch_source(fixed):
    src=prior.touch_source(fixed)
    if not fixed: return src
    fn='static esp_err_t display_service_lvgl_touch_read('
    src=once(src,fn,'extern bool loom660_touch(lv_indev_t *, int, int, int);\n'+fn)
    src=once(src,'    if (session->exit_request_cb && display_service_process_exit_gesture_internal(','''    bool app_input = loom660_touch(session->lvgl_touch_indev, snapshot.count,
                                   snapshot.points[0].x, snapshot.points[0].y);
    if (!app_input && session->exit_request_cb && display_service_process_exit_gesture_internal(''')
    a=src.index(fn)
    b=src.index('    bool app_input =',a)
    lines=src[a:b].splitlines(True)
    assert sum(l.strip()=='return err;' for l in lines)==3
    return src[:a]+''.join((l.replace('return err;', 'loom660_touch(session->lvgl_touch_indev, -1, 0, 0);') if l.strip()=='return err;' else '')+l for l in lines)+src[b:]

def prepare(main):
    types.FunctionType(prior.prepare.__code__,dict(vars(prior),OUT=OUT,touch_source=touch_source))(main)
    shutil.copyfile(HERE/'edge.inc',main.parent/assets.WIDGETS/'edge.inc')
    ctl=main/'loom_launcher_control.inc'
    src=once(ctl.read_text(),'    const bool agent_query=', '''    const bool grip_query=p && !submit && p[0]==0x47;
    const bool agent_query=''')
    src=once(src,'!wifi_query && !agent_query','!grip_query && !wifi_query && !agent_query')
    src=once(src,'    if(wifi_query || agent_query) {','''    if(grip_query || wifi_query || agent_query) {
        extern uint32_t loom660_status(void);''')
    src=once(src,'out+8,agent_query?', 'out+8,grip_query?loom660_status():agent_query?')
    ctl.write_text(src)

def build():
    recipe=inspect.getsource(prior.build)
    recipe=recipe.replace("'641','656'","'641','660'").replace('base=654','base=658')
    for k in ('speech-profile-dev-656','656.elf','656.map','PASS 656'):
        recipe=recipe.replace(k,k.replace('656','660'))
    scope=dict(vars(prior),BASE=BASE,OUT=OUT,prepare=prepare)
    exec(recipe,scope)
    scope['build']()
    elf=(OUT/'660.elf').read_bytes()
    assert all(s in elf for s in [b'loom660_touch',b'grip660_delete',b'loom660_status'])
    meta=OUT/'BUILD.json'
    doc=json.loads(meta.read_bytes())
    doc['swipe_home'].update(grip_x=[160,319],grip_start_bottom_px=28,grip_up_px=16,
          grip_tap_ms=500,grip_release_tolerance_px=4,usb_status='G',
          shell_intercept='only outside foreground App when exit_request_cb is registered')
    meta.write_text(json.dumps(doc,indent=2)+'\n')
    print('PASS 660 foreground grip, USB reporting, SYSTEM unchanged')

if __name__=='__main__': build()
