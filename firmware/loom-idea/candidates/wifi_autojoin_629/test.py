"""Run the target STA initializer, boot worker, v1 file reader and event binding on a virtual radio."""
from build import HERE,BASE,integrate
from pathlib import Path
import shutil,subprocess,tempfile

with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp)
    main=d/'main'
    shutil.copytree(BASE/'board/inputs/s31/main',main)
    integrate(main)
    source=(main/'ui_575.inc').read_text()
    runner=(main/'loom_launcher_runner.inc').read_text()
    assert runner.index('!launcher_first_frame(')<runner.index('if(job==1) w629_boot()')<runner.index('s_resident_launcher.admitted = true;')
    radio=source[source.index('esp_err_t loom_config_static_sta_ready'):source.index('#include "freertos/FreeRTOS.h"')]
    profile=source[source.index('/* Host-verified Wi-Fi record'):source.index('#ifndef LOOM584_HOST\n/* Uses the existing factory')]
    (d/'radio.inc').write_text(radio)
    (d/'storage.inc').write_text(profile)
    shutil.copyfile(main/'wifi.inc',d/'wifi.inc')
    shutil.copyfile(HERE/'test.c',d/'test.c')
    subprocess.run(['cc','-std=gnu11','-g','-Wall','-Wextra','-Werror','-Wno-unused-parameter',
        '-fsanitize=address,undefined','test.c','-o','test'],cwd=d,check=True)
    subprocess.run([d/'test'],cwd=d,check=True,timeout=10)
    watch=source[source.index('/* UI thread owns the pending secrets'):source.index('static size_t m575_cap')]
    (d/'wifi_watch_605.inc').write_text(watch)
    harness=(HERE.with_name('wifi_remember_605')/'test_wifi_watch_605.c').read_text()
    harness=harness.replace('static bool m575_connect(','''static _Atomic(l605_network *) w629_request;
static atomic_bool w629_manual_ok;
static atomic_uint w629_before_manual;
static bool w629_submit(''')
    harness=harness.replace('++connections;', '''++connections;
    atomic_store(&w629_manual_ok,sent);
    atomic_store(&w629_before_manual,atomic_load(&l605_associations));''')
    harness=harness.replace('l605_pending->generation==0','atomic_load(&w629_before_manual)==0')
    harness=harness.replace('PASS manual only','PASS manual persistence')
    (d/'watch.c').write_text(harness)
    subprocess.run(['cc','-std=gnu11','-g','-Wall','-Werror','-fsanitize=address,undefined',
                    'watch.c','-o','watch'],cwd=d,check=True)
    subprocess.run([d/'watch'],cwd=d,check=True,timeout=10)
