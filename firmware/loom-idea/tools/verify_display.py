"""One-shot host fault injection + real SDK translation-unit compile. No device."""
from pathlib import Path
import argparse, hashlib, json, shlex, subprocess, tempfile, time

PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT.parents[1]
STAGE = PROJECT/'.deps/display-build-343'
SDK = ROOT/'firmware/.build-cache/builds/2026-10-27-native-control-01/esp-idf'
SCENARIOS = ('happy','diagnostic_screen','missing_baseline','open_error_null','open_error_handle',
    'open_success_null','info_error','missing_touch_info','missing_touch_registration',
    'touch_registration_error','late_open','wrong_task','lock_error','late_lock',
    'null_display','geometry_mismatch','snapshot_error','snapshot_count','snapshot_bounds',
    'snapshot_negative','snapshot_valid','wrong_test','duplicate_probe','clock_rollback',
    'microsecond_rollback','negative_clock','close_error','late_close','invalid_budget',
    'reentrancy','rollback_open','null_task','wrong_close_task','duplicate_init','null_status')
LOCAL = ('components/loom_display/loom_display.c','components/loom_display/include/loom_display.h',
    'components/loom_display/CMakeLists.txt','components/loom_owner/loom_owner.c',
    'components/loom_owner/include/loom_owner.h','components/loom_control/include/loom_control.h',
    'tests/test_display_adapter.c','tools/verify_display.py','DISPLAY.md','OWNER.md')
LEAVES = ('esp_display_present.h','esp_lcd_touch.h','lvgl.h','esp_timer.h',
          'freertos/FreeRTOS.h','freertos/task.h')
EXTERNAL = ('components/display_service/include/display_service.h',
    'components/display_service/src/display_service.c','components/display_service/src/display_service_lvgl.c',
    'build/compile_commands.json','build/toolchain/cflags','build/config/sdkconfig.h')
PINS = [PROJECT/n for n in LOCAL] + [PROJECT/'tests/display_shim'/n for n in LEAVES] + [STAGE/n for n in EXTERNAL]
PINS += [SDK/'components/esp_common/include'/n for n in ('esp_err.h','esp_compiler.h')]

def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def fingerprints(): return {str(p.relative_to(ROOT)):sha(p) for p in PINS}

def run(command, cwd=None, timeout=25):
    result = subprocess.run(command,cwd=cwd,text=True,capture_output=True,timeout=timeout)
    body = result.stdout+result.stderr
    print(body, end='' if body.endswith('\n') else '\n', flush=True)
    return dict(command=command,cwd=str(cwd) if cwd else None,exit=result.returncode,output=body)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args();started=time.monotonic()
    with args.output.open('x') as stream:
        report=dict(passed=False,device_requests=0,real_backend_calls=0,
                    runtime_verified=False,deployment_ready=False,full_idf_link=False,scenarios=[])
        try:
            report['source_sha256']=fingerprints()
            includes=[PROJECT/'tests/display_shim',STAGE/'components/display_service/include',
                PROJECT/'components/loom_display/include',PROJECT/'components/loom_owner/include',
                PROJECT/'components/loom_control/include',SDK/'components/esp_common/include',STAGE/'build/config']
            with tempfile.TemporaryDirectory(prefix='loom-display-host-') as temporary:
                binary=Path(temporary)/'test-display'
                command=['/usr/bin/clang','-std=c11','-Wall','-Wextra','-Werror',
                    '-fsanitize=address,undefined','-g',*['-I'+str(p) for p in includes],
                    str(PROJECT/'components/loom_display/loom_display.c'),
                    str(PROJECT/'components/loom_owner/loom_owner.c'),
                    str(PROJECT/'tests/test_display_adapter.c'),'-o',str(binary)]
                print('346 HOST: actual adapter C + frozen display_service.h; leaf shims/fake only',flush=True)
                report['host_compile']=run(command)
                assert report['host_compile']['exit']==0, 'host compilation failed; no retry'
                for name in SCENARIOS:
                    receipt=run([str(binary),name],timeout=3)
                    report.setdefault('host_receipts',[]).append(receipt)
                    assert receipt['exit']==0 and receipt['output']=='PASS '+name+'\n', name+' failed; no retry'
                    report['scenarios'].append(name)
            # Reuse the fixed *compile context*, never its object/output target.
            entries=json.loads((STAGE/'build/compile_commands.json').read_text())
            entry=[v for v in entries if v['file']==str(STAGE/'main/main.c')]
            assert len(entry)==1
            entry=entry[0];command=shlex.split(entry['command'])
            assert Path(entry['directory']).resolve()==(STAGE/'build').resolve()
            assert command.count('-o')==command.count('-c')==1
            assert command[command.index('-c')+1]==entry['file']
            assert not any(v in command for v in ('-MF','-MD','-MMD','-MJ','-save-temps'))
            assert command[0].endswith('/riscv32-esp-elf-gcc') and Path(command[0]).is_file()
            output=args.output.resolve().with_suffix('.riscv.o')
            assert not output.exists() and not output.is_relative_to(STAGE)
            command[command.index('-o')+1]=str(output)
            command[command.index('-c')+1]=str(PROJECT/'components/loom_display/loom_display.c')
            command[1:1]=['-I'+str(PROJECT/'components'/name/'include') for name in ('loom_display','loom_owner','loom_control')]
            assert not any('display_shim' in v for v in command)
            report['cross_compiler_sha256']=sha(Path(command[0]))
            print('346 CROSS: real SDK headers; fresh relocatable object ONLY; no firmware link',flush=True)
            report['cross_compile']=run(command,cwd=STAGE/'build',timeout=30)
            assert report['cross_compile']['exit']==0
            readelf=Path(command[0]).with_name('riscv32-esp-elf-readelf')
            report['object_header']=run([str(readelf),'-h',str(output)])
            body=report['object_header']['output']
            assert report['object_header']['exit']==0 and 'ELF32' in body and 'RISC-V' in body and 'REL (Relocatable file)' in body
            report['object']=dict(path=str(output),bytes=output.stat().st_size,sha256=sha(output))
            report['sources_unchanged']=fingerprints()==report['source_sha256']
            report['actual_tests']=len(report['scenarios'])
            report['passed']=report['sources_unchanged'] and tuple(report['scenarios'])==SCENARIOS
        except Exception as error:
            report.update(exception_class=type(error).__name__,detail=str(error))
        finally:
            report['seconds']=round(time.monotonic()-started,6)
            json.dump(report,stream,ensure_ascii=False,indent=2)
    print('346 DISPLAY OFFLINE PASS='+str(report['passed'])+'; RUNTIME_NOT_READY; DEVICE0',flush=True)
    return 0 if report['passed'] else 1

if __name__=='__main__': raise SystemExit(main())
