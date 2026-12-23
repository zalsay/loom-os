"""348: fixed compile context only; frozen 347 policy, fresh objects, no link."""
from pathlib import Path
import argparse,hashlib,json,shlex,tempfile,time
import display_receipts as frozen

PROJECT,ROOT,UPSTREAM,COMP,SDK=frozen.PROJECT,frozen.ROOT,frozen.UPSTREAM,frozen.COMP,frozen.SDK
DEST=PROJECT/'.deps/display-receipts-348'
PREVIOUS=PROJECT/'.deps/display-receipts-347'
DATABASE=UPSTREAM/'build/compile_commands.json'
CFLAGS=UPSTREAM/'build/toolchain/cflags'
COMPILER=ROOT/'firmware/.build-cache/idf-tools/tools/riscv32-esp-elf/esp-16.1.0_20260609/riscv32-esp-elf/bin/riscv32-esp-elf-gcc'
PINS={PROJECT/'tools/display_receipts.py':'d2bebeae30f99bc5c8582e2fb5ef50959e107e39589250a4bd20bbcf175535d7',
    DATABASE:'631dfd54e897a9565d2aabb3df1163cbe91d62903568c3ad40ac2433de965c40',
    CFLAGS:'4917e976e49e0d826faeff0f13b3eaf2f2045f7cd0a7143e56ae34b9c49e1936',
    UPSTREAM/COMP/'src/display_present_lease.h':'18b2b7a79b8cf93bf22a873d69cb55bfa1494ad0d177800b4eede7e660a5e7f3',
    UPSTREAM/COMP/'src/display_service_present.h':'9189a063c470709967b31af45458058bee9512362c2630c7f7e502ac4f9de08d',
    UPSTREAM/COMP/'src/display_service_target.h':'d23bcb81625fcd979f5500b4d5834f4ee48ff28a3f30b4cac534324a80689c80',
    UPSTREAM/COMP/'src/display_present_lease.c':'26184f7b4cf6cc39b6180e6622d374f4aa94ff3ae9691cdf35b0aaf31f7d8561'}

def compile_argv(entry,source,output):
    """Keep overlay headers first, fixed neighbors next, SDK context unchanged."""
    assert source in ('display_service.c','display_service_lvgl.c')
    old=UPSTREAM/COMP/'src'/source
    assert Path(entry['directory']).resolve()==(UPSTREAM/'build').resolve()
    assert entry['file']==str(old)
    command=shlex.split(entry['command'])
    assert command[0]==str(COMPILER)
    assert command.count('-c')==command.count('-o')==1
    assert command[command.index('-c')+1]==str(old)
    forbidden=('-M','-save-temps','-fprofile','--coverage','-ftest-coverage','-fstack-usage','-fdump','-fopt-info','-Wp,')
    assert not any(x.startswith(forbidden) or 'shim' in x for x in command)
    assert all(x=='@'+str(CFLAGS) for x in command if x.startswith('@'))
    assert output.is_absolute() and output.name==source+'.riscv.o'
    assert not output.resolve().is_relative_to(PROJECT.resolve()) and not output.exists()
    command[command.index('-c')+1]=str(DEST/COMP/'src'/source)
    command[command.index('-o')+1]=str(output)
    command[1:1]=['-I'+str(DEST/COMP/'include'),'-I'+str(DEST/COMP/'src'),'-I'+str(UPSTREAM/COMP/'src')]
    return command

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',required=True,type=Path);args=ap.parse_args()
    output=args.output.resolve();assert not output.is_relative_to(PROJECT.resolve())
    started=time.monotonic()
    report=dict(passed=False,device_requests=0,full_idf_link=False,scenarios=[],host_receipts=[],cross_compile=[],objects=[],
        cross_status={n:'not_run' for n in ('display_service.c','display_service_lvgl.c')},logic_changed=False)
    with output.open('x') as stream:
        try:
            assert all(frozen.sha(p)==h for p,h in PINS.items())
            response=shlex.split(CFLAGS.read_text())
            assert not any(x.startswith(('@','-M','-o','-save-temps','-fdump','-fprofile')) for x in response)
            original,patched=frozen.overlay()
            assert all(hashlib.sha256(body.encode()).hexdigest()==frozen.sha(PREVIOUS/COMP/n) for n,body in patched.items())
            report['input_pins']={str(p.relative_to(ROOT)):h for p,h in PINS.items()}
            report['upstream_pins']=frozen.PINS
            DEST.mkdir()
            for n,body in patched.items():
                p=DEST/COMP/n;p.parent.mkdir(parents=True,exist_ok=True)
                with p.open('x') as f:f.write(body)
            report['overlay_sha256']={n:frozen.sha(DEST/COMP/n) for n in patched}
            names=('display_service_session_slot_contains','display_service_session_valid_internal',
                'display_service_session_alloc_internal','display_service_session_free_internal',
                'display_service_session_begin_close_internal','display_service_session_abort_close_internal',
                'display_service_session_get_failure','display_service_session_acquire_producer_internal',
                'display_service_handoff','display_service_presenter_validate','display_service_close')
            lvgl_names=('display_service_lvgl_present_teardown','display_service_lvgl_present_quiesce')
            pieces=[frozen.function(patched['src/display_service.c'],n) for n in names]
            pieces.extend(frozen.function(patched['src/display_service_lvgl.c'],n) for n in lvgl_names)
            report['extracted_functions']={n:hashlib.sha256(b.encode()).hexdigest() for n,b in zip(names+lvgl_names,pieces)}
            generated=output.with_suffix('.functions.inc')
            with generated.open('x') as f:f.write('\n\n'.join(pieces)+'\n')
            includes=[PROJECT/'tests/receipt_shim',PROJECT/'tests/display_shim',DEST/COMP/'include',DEST/COMP/'src',
                UPSTREAM/COMP/'src',SDK/'components/esp_common/include',UPSTREAM/'build/config',output.parent]
            with tempfile.TemporaryDirectory(prefix='loom-receipts348-') as temp:
                binary=Path(temp)/'test'
                command=['/usr/bin/clang','-std=c11','-Wall','-Wextra','-Werror','-fsanitize=address,undefined','-g',
                    '-DFUNCTIONS_INCLUDE="'+str(generated)+'"',*['-I'+str(p) for p in includes],
                    str(PROJECT/'tests/test_display_receipts.c'),str(UPSTREAM/COMP/'src/display_present_lease.c'),'-o',str(binary)]
                report['host_compile']=frozen.run(command);assert report['host_compile']['exit']==0,'host compile failed; no retry'
                for name in frozen.SCENARIOS:
                    r=frozen.run([str(binary),name],timeout=3);report['host_receipts'].append(r)
                    assert r['exit']==0 and r['output']=='PASS '+name+'\n',name
                    report['scenarios'].append(name)
            entries=json.loads(DATABASE.read_text())
            for source in report['cross_status']:
                matches=[e for e in entries if e['file']==str(UPSTREAM/COMP/'src'/source)];assert len(matches)==1
                obj=output.with_name(source+'.riscv.o')
                command=compile_argv(matches[0],source,obj)
                report['cross_status'][source]='started'
                r=frozen.run(command,cwd=UPSTREAM/'build');report['cross_compile'].append(r)
                report['cross_status'][source]='passed' if r['exit']==0 else 'failed'
                assert r['exit']==0,source+' compile failed; no retry'
                report['objects'].append(dict(path=str(obj),bytes=obj.stat().st_size,sha256=frozen.sha(obj)))
            assert all(frozen.sha(p)==h for p,h in PINS.items())
            assert all(frozen.sha(UPSTREAM/COMP/n)==h for n,h in frozen.PINS.items())
            assert all(frozen.sha(DEST/COMP/n)==h==frozen.sha(PREVIOUS/COMP/n) for n,h in report['overlay_sha256'].items())
            report['passed']=tuple(report['scenarios'])==frozen.SCENARIOS and len(report['objects'])==2
        except Exception as e:report.update(exception_class=type(e).__name__,detail=str(e))
        finally:
            report['actual_tests']=len(report['scenarios']);report['seconds']=round(time.monotonic()-started,6)
            json.dump(report,stream,ensure_ascii=False,indent=2)
    print('348 OFFLINE PASS='+str(report['passed'])+'; OBJECTS='+str(len(report['objects']))+'; NO LINK/RTOS; DEVICE0; RUNTIME_NOT_READY',flush=True)
    return 0 if report['passed'] else 1

if __name__=='__main__':raise SystemExit(main())
