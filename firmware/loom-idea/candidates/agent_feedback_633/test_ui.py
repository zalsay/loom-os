"""Native LVGL pointer exercise. Synthetic settings and a controllable worker; no device I/O."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import subprocess, tempfile, shutil, sys, runpy
from cryptography.hazmat.primitives.asymmetric import ec
HERE=Path(__file__).resolve().parent
C=HERE.parent
sys.path.insert(0,str(C/'agent_nand_631'))
import build as prior

def generate(work, integrate, old):
    main=work/('before' if old else 'after')
    shutil.copytree(prior.BASE/'board/inputs/s31/main',main)
    integrate(main,test_key=ec.generate_private_key(ec.SECP256R1()))
    archived=next((C.parents[2]/'copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录').glob('*-idea-595-empty-app-settings-audit'))
    overlay=runpy.run_path(str(archived/'check.py'))['overlay_fixture']('594')
    prefix=overlay.split('#include "/')[0]
    prefix=prefix.replace('#include "lvgl.h"','#include "lvgl.h"\n#include "src/widgets/buttonmatrix/lv_buttonmatrix_private.h"')
    ui=(main/'ui_575.inc').read_text()
    net=(C/'wifi_remember_605/test_ui_605.py').read_text().split("NETWORK_FIXTURE=r'''")[1].split("'''")[0]
    ui=ui[:ui.index('/* Host-verified Wi-Fi')]+net+ui[ui.index('enum { M584_WAIT_MS'):]
    ui=ui.replace('#include "esp_timer.h"\n#include "wifi.inc"\n#include "agent.inc"',(HERE/'mock.inc').read_text())
    ui=ui.replace('#include "adapter.inc"','')
    (main/'ui_575.inc').write_text(ui)
    fixture=(C/'model_no_selftest_587/native_model_fixture.c').read_text()
    helpers=fixture[fixture.index('static lv_color_t pixels'):fixture.index('static void click(')].replace('strstr(lv_label_get_text(p),phrase)','!strcmp(lv_label_get_text(p),phrase)')
    (main/'fixture.c').write_text(prefix+'\n#include "ui_575.inc"\n'+helpers+(HERE/'pointer.inc').read_text())
    return main

def test():
    vendor=prior.agent.STABLE/'vendor/loom_frozen_components'
    lv=vendor/'lvgl__lvgl'
    lua=vendor/'georgik__lua'
    flags=['/usr/bin/clang','-std=c11','-O0','-D_DARWIN_C_SOURCE','-DLV_CONF_SKIP=1','-DLV_COLOR_DEPTH=16',
           '-DLV_DPI_DEF=130','-DLV_MEM_SIZE=1048576','-DLV_USE_THEME_DEFAULT=1','-DMAKE_LIB','-DCONFIG_LUA_MAXSTACK=1000000',
           '-DLV_FONT_MONTSERRAT_24=1','-DLV_FONT_MONTSERRAT_36=1','-I'+str(lv),'-I'+str(lua/'lua'),'-I'+str(lua/'include')]
    with tempfile.TemporaryDirectory(prefix='loom633-lvgl-') as folder:
        work=Path(folder)
        def compile_one(pair):
            i,source=pair
            obj=work/f'{i}.o'
            subprocess.run([*flags,'-c',source,'-o',obj],check=True,timeout=30)
            return obj
        with ThreadPoolExecutor(max_workers=6) as pool:
            objects=list(pool.map(compile_one,enumerate(sorted((lv/'src').rglob('*.c'))+[lua/'lua/onelua.c'])))
        for old in (True,False):
            integrate=prior.integrate if old else runpy.run_path(str(HERE/'build.py'))['integrate']
            main=generate(work,integrate,old)
            exe=main/'fixture'
            subprocess.run([*flags,'-DBEFORE='+str(int(old)),main/'fixture.c',*objects,'-o',exe],check=True,timeout=30)
            subprocess.run([exe],check=True,timeout=12)
if __name__=='__main__': test()
