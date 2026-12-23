"""658: recognize App Home gestures before LVGL hit testing, including late first points."""
from pathlib import Path
import sys, inspect, types, shutil, json
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.with_name('swipe_input_656')))
import build_swipe as prior
from build_swipe import once, assets, extract
OUT=prior.OUT.with_name('loom658')
BASE=prior.BASE.with_name('2026-12-20-ep04-idea-656-swipe-input')

def touch_source(fixed):
    src=prior.touch_source(fixed)
    if not fixed: return src
    fn='static esp_err_t display_service_lvgl_touch_read('
    src=once(src,fn,'extern void loom658_touch(lv_indev_t *, int, int, int);\n'+fn)
    marker='    session->touch_cached_count = *count;'
    src=once(src,marker,'''    if (!session->exit_request_cb)
        loom658_touch(session->lvgl_touch_indev, snapshot.count,
                      snapshot.points[0].x, snapshot.points[0].y);
'''+marker)
    # I/O errors must not turn a partly completed drag into a release.
    a=src.index(fn)
    b=src.index(marker,a)
    body=src[a:b]
    assert body.count('return err;')==3
    body=body.replace('return err;', 'loom658_touch(session->lvgl_touch_indev, -1, 0, 0);\n        return err;')
    return src[:a]+body+src[b:]

def prepare(main):
    types.FunctionType(prior.prepare.__code__,dict(vars(prior),OUT=OUT,touch_source=touch_source))(main)
    shutil.copyfile(HERE/'edge.inc',main.parent/assets.WIDGETS/'edge.inc')

def build():
    recipe=inspect.getsource(prior.build)
    recipe=recipe.replace("'641','656'","'641','658'").replace('base=654','base=656')
    recipe=recipe.replace('speech-profile-dev-656','speech-profile-dev-658').replace('656.elf','658.elf').replace('656.map','658.map').replace('PASS 656','PASS 658')
    scope=dict(vars(prior),BASE=BASE,OUT=OUT,prepare=prepare)
    exec(recipe,scope)
    scope['build']()
    elf=(OUT/'658.elf').read_bytes()
    assert b'loom658_touch' in elf and b'grip658_delete' in elf and b'edge645_event' not in elf
    meta=OUT/'BUILD.json'
    doc=json.loads(meta.read_bytes())
    doc['swipe_home'].update(start_bottom_px=28,up_px=52,center_x=[128,351],
          center_start_bottom_px=64,center_up_px=36,max_ms=1200,release_tolerance_px=10,
          app_touch_period_ms=10)
    meta.write_text(json.dumps(doc,indent=2)+'\n')

if __name__=='__main__': build()
