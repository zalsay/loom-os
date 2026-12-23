"""349: isolated atomic publication, one-shot sanitizers and real SDK object."""
from pathlib import Path
import argparse,hashlib,json,shlex,subprocess,tempfile,time
import display_receipts_compile as context

PROJECT,ROOT=context.PROJECT,context.ROOT
SOURCE=PROJECT/'components/loom_display/loom_display_publication.c'
INCLUDE=PROJECT/'components/loom_display/include'
TEST=PROJECT/'tests/test_display_publication.c'
UNIT=('initial_empty','active_and_pending','wrong_tuple','invalid_arguments','fault_rejects',
      'close_sticky','writer_collision','reader_odd','coherent_errors','exhaustion')
THREAD=('concurrent_snapshots','concurrent_close')
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def run(argv,cwd=ROOT,timeout=15):
    start=time.monotonic()
    try:
        r=subprocess.run([str(a) for a in argv],cwd=cwd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=timeout)
        code,body=r.returncode,r.stdout
    except subprocess.TimeoutExpired as e:
        code,body=124,e.stdout or ''
        if isinstance(body,bytes): body=body.decode(errors='replace')
        body+='\nTIMEOUT; NO RETRY\n'
    print(body,end='',flush=True)
    return dict(argv=[str(a) for a in argv],cwd=str(cwd),exit=code,output=body,seconds=time.monotonic()-start)
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',required=True,type=Path);args=ap.parse_args()
    out=args.output.resolve();assert not out.is_relative_to(PROJECT.resolve())
    report=dict(passed=False,device_requests=0,integrated=False,full_link=False,receipts=[],scenarios=[],objects=[])
    start=time.monotonic()
    with out.open('x') as stream:
        try:
            pins={**context.PINS};assert all(sha(p)==h for p,h in pins.items())
            report['pins']={str(p):h for p,h in pins.items()}
            report['sources']={str(p.relative_to(PROJECT)):sha(p) for p in (SOURCE,INCLUDE/'loom_display_publication.h',TEST,Path(__file__))}
            with tempfile.TemporaryDirectory(prefix='loom-publication349-') as temp:
                for sanitizer,names in (('address,undefined',UNIT),('thread',THREAD)):
                    binary=Path(temp)/('test-'+sanitizer.replace(',','-'))
                    command=['/usr/bin/clang','-std=c11','-Wall','-Wextra','-Werror','-g','-O1','-pthread',
                        '-fsanitize='+sanitizer,'-I'+str(INCLUDE),str(SOURCE),str(TEST),'-o',str(binary)]
                    r=run(command);report['receipts'].append(r);assert r['exit']==0,'sanitizer compile; no retry'
                    for name in names:
                        r=run([binary,name]);report['receipts'].append(r)
                        assert r['exit']==0 and r['output']=='PASS '+name+'\n',name+'; no retry'
                        report['scenarios'].append(dict(name=name,sanitizer=sanitizer))
            entries=json.loads(context.DATABASE.read_text())
            old=context.UPSTREAM/context.COMP/'src/display_service.c'
            matches=[e for e in entries if e['file']==str(old)];assert len(matches)==1
            entry=matches[0];assert Path(entry['directory']).resolve()==(context.UPSTREAM/'build').resolve()
            command=shlex.split(entry['command']);assert command[0]==str(context.COMPILER)
            assert command.count('-c')==command.count('-o')==1 and command[command.index('-c')+1]==str(old)
            forbidden=('-M','-save-temps','-fprofile','--coverage','-ftest-coverage','-fstack-usage','-fdump','-fopt-info','-Wp,')
            assert not any(x.startswith(forbidden) or 'shim' in x for x in command)
            assert all(x=='@'+str(context.CFLAGS) for x in command if x.startswith('@'))
            response=shlex.split(context.CFLAGS.read_text())
            assert not any(x.startswith(('@','-M','-o','-save-temps','-fdump','-fprofile')) for x in response)
            obj=out.with_name('loom_display_publication.c.riscv.o');assert not obj.exists()
            command[command.index('-c')+1]=str(SOURCE);command[command.index('-o')+1]=str(obj)
            command[1:1]=['-I'+str(INCLUDE)]
            r=run(command,cwd=context.UPSTREAM/'build');report['receipts'].append(r);assert r['exit']==0,'SDK compile; no retry'
            nm=context.COMPILER.with_name('riscv32-esp-elf-nm')
            r=run([nm,'-u',obj]);report['receipts'].append(r)
            assert r['exit']==0 and '__atomic' not in r['output'] and '__sync' not in r['output'],'blocking helper'
            report['objects'].append(dict(path=str(obj),bytes=obj.stat().st_size,sha256=sha(obj)))
            assert all(sha(p)==h for p,h in pins.items())
            assert all(sha(PROJECT/p)==h for p,h in report['sources'].items())
            report['passed']=len(report['scenarios'])==12 and len(report['objects'])==1
        except Exception as e: report.update(exception_class=type(e).__name__,detail=str(e))
        finally:
            report['seconds']=time.monotonic()-start
            json.dump(report,stream,ensure_ascii=False,indent=2)
    print('349 ISOLATED PASS='+str(report['passed'])+'; TESTS='+str(len(report['scenarios']))+'; OBJECTS='+str(len(report['objects']))+'; NOT WIRED; DEVICE0; RUNTIME_NOT_READY',flush=True)
    return 0 if report['passed'] else 1
if __name__=='__main__': raise SystemExit(main())
