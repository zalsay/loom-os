"""352: exclusive one-shot host-only model validation, no SDK or target import."""
from pathlib import Path
import argparse,hashlib,json,subprocess,tempfile,time
PROJECT=Path(__file__).resolve().parents[1]
ROOT=PROJECT.parents[1]
NAMES=('invalid_arguments','normal_order','late_entry','inflight_close','capacity_close',
    'close_sticky','callback_error','quiesce_failure','detach_failure','restore_failure',
    'destroy_failure','stress_close')
FILES=('tests/lifetime_model.h','tests/lifetime_model.c','tests/test_lifetime_model.c',
    'tools/verify_lifetime_model.py','LIFETIME.md')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def expected():return [dict(name=n,sanitizer=s) for s in ('address,undefined','thread') for n in NAMES]
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True);args=ap.parse_args()
    out=args.output.resolve();assert not out.is_relative_to(PROJECT)
    report=dict(passed=False,device_requests=0,integrated=False,full_link=False,
        sdk_compile_attempts=0,rtos_verified=False,hardware_release_verified=False,receipts=[],scenarios=[])
    start=time.monotonic();stage='source_binding'
    with out.open('x') as stream,out.with_suffix('.trace.jsonl').open('x') as trace:
        def run(label,argv):
            nonlocal stage
            stage=label;began=time.monotonic()
            try:
                p=subprocess.run([str(x) for x in argv],cwd=ROOT,stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,text=True,timeout=15)
                code,body=p.returncode,p.stdout
            except subprocess.TimeoutExpired as e:
                code,body=124,e.stdout or ''
                if isinstance(body,bytes):body=body.decode(errors='replace')
                body+='\nTIMEOUT; NO RETRY\n'
            r=dict(label=label,argv=[str(x) for x in argv],cwd=str(ROOT),exit=code,output=body,seconds=time.monotonic()-began)
            report['receipts'].append(r);trace.write(json.dumps(r)+'\n');trace.flush()
            print(label+'\n'+body,end='',flush=True)
            assert code==0,label+' failed; no retry'
            return r
        try:
            report['sources']={n:sha(PROJECT/n) for n in FILES}
            with tempfile.TemporaryDirectory(prefix='loom-lifetime352-') as temp:
                for sanitizer in ('address,undefined','thread'):
                    binary=Path(temp)/('model-'+sanitizer.replace(',','-'))
                    run(sanitizer+'/compile',['/usr/bin/clang','-std=c11','-Wall','-Wextra','-Werror',
                        '-g','-O1','-pthread','-fsanitize='+sanitizer,'-I'+str(PROJECT/'tests'),
                        str(PROJECT/'tests/lifetime_model.c'),str(PROJECT/'tests/test_lifetime_model.c'),'-o',binary])
                    for name in NAMES:
                        r=run(sanitizer+'/'+name,[binary,name])
                        assert r['output']=='PASS '+name+'\n',name+' unexpected receipt'
                        report['scenarios'].append(dict(name=name,sanitizer=sanitizer))
            assert all(sha(PROJECT/n)==h for n,h in report['sources'].items())
            report['passed']=report['scenarios']==expected() and len(report['receipts'])==26
        except Exception as e:report.update(exception_class=type(e).__name__,detail=str(e),failed_stage=stage)
        finally:
            report['seconds']=time.monotonic()-start
            report['actual_scenario_executions']=len(report['scenarios'])
            json.dump(report,stream,indent=2)
    print('352 PASS='+str(report['passed'])+'; RUNS='+str(len(report['scenarios']))+
        '; HOST MODEL ONLY; NOT WIRED; NO HARDWARE RELEASE PROOF; DEVICE0; RUNTIME_NOT_READY',flush=True)
    return 0 if report['passed'] else 1
if __name__=='__main__':raise SystemExit(main())
