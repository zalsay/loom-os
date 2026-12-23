"""350: one-shot deterministic schedules plus uninstrumented regressions."""
from pathlib import Path
import argparse,hashlib,json,tempfile,time
import verify_publication as frozen

PROJECT,ROOT=frozen.PROJECT,frozen.ROOT
TEST=PROJECT/'tests/test_publication_interleavings.c'
HOOK=PROJECT/'tests/publication_test_hooks.h'
PINS={frozen.SOURCE:'6bfbbaa01ed6ff4ffc9fa2c6233dbcd045dad5d6d96c37ac45e1bae96997eb0c',
    frozen.INCLUDE/'loom_display_publication.h':'4c6cd3c8e1b65d10aee06353b66e167587848d50fcd6d26882c2e1fcf8af30f2',
    frozen.TEST:'d938bf56cb97fbb88fd02bd6c1c1a6b4798d0cf3cb0f32eaccda7b7c6a841cac',
    PROJECT/'tools/verify_publication.py':'c4aa8fc63a0e45833877807f7ceeba0b3e2b49212699766c4331a144ff43cc04'}
# name -> actual hook point, explicit BUSY results, CLOSED results, old views
EXPECTED={
    'writer_odd_read':(1,1,0,0), 'writer_payload_close':(2,1,2,0),
    'writer_even_close':(3,0,2,0), 'reader_version_change':(4,1,0,0),
    'reader_payload_change':(5,1,0,0), 'writer_collision':(1,1,0,0),
    'reader_close_after_latch':(5,0,0,1)}
ANCHORS=(
    ('    atomic_store_explicit(&p->version, v + 1u, memory_order_seq_cst);','PUB_HOOK_WRITER_ODD'),
    ('    atomic_store_explicit(&p->flags, s->flags, memory_order_seq_cst);','PUB_HOOK_WRITER_PAYLOAD'),
    ('    atomic_store_explicit(&p->version, v + 2u, memory_order_seq_cst);','PUB_HOOK_WRITER_EVEN'),
    ('    if (first & 1u) return LOOM_PUB_BUSY;','PUB_HOOK_READER_FIRST'),
    ('    view.terminal = atomic_load_explicit(&p->terminal, memory_order_seq_cst);','PUB_HOOK_READER_PAYLOAD'))
PREFIX='#include "publication_test_hooks.h"\n'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def instrument(original):
    assert 'loom_pub_test_hook' not in original and 'publication_test_hooks.h' not in original
    body=original
    for anchor,point in ANCHORS:
        assert body.count(anchor)==1
        body=body.replace(anchor,anchor+'\n    loom_pub_test_hook('+point+', p);',1)
    generated=PREFIX+body
    assert reconstruct(generated)==original
    return generated
def reconstruct(generated):
    assert generated.startswith(PREFIX);body=generated[len(PREFIX):]
    for _,point in ANCHORS:
        line='\n    loom_pub_test_hook('+point+', p);';assert body.count(line)==1
        body=body.replace(line,'',1)
    return body
def expected_output(name):
    point,busy,closed,stale=EXPECTED[name]
    return f'COVER {name} point={point} hits=1 busy={busy} closed={closed} stale={stale}\nPASS {name}\n'
def expected_scenarios():
    return [dict(family=family,name=n,sanitizer=sanitizer)
        for family,sanitizer,names in (
            ('original','address,undefined',frozen.UNIT),('original','thread',frozen.THREAD),
            ('controlled','address,undefined',EXPECTED),('controlled','thread',EXPECTED)) for n in names]
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',required=True,type=Path);args=ap.parse_args()
    out=args.output.resolve();assert not out.is_relative_to(PROJECT.resolve())
    report=dict(passed=False,device_requests=0,integrated=False,sdk_compile_attempts=0,full_link=False,
        receipts=[],scenarios=[],production_changed=False)
    started=time.monotonic();stage='inputs'
    with out.open('x') as stream, out.with_suffix('.trace.jsonl').open('x') as trace:
        def run(label,argv):
            nonlocal stage
            stage=label
            receipt=dict(label=label,**frozen.run(argv,timeout=15))
            report['receipts'].append(receipt)
            trace.write(json.dumps(receipt,ensure_ascii=False)+'\n');trace.flush()
            assert receipt['exit']==0,label+' failed; no retry'
            return receipt
        try:
            assert all(sha(p)==h for p,h in PINS.items())
            report['pins']={str(p):h for p,h in PINS.items()}
            report['sources']={str(p.relative_to(PROJECT)):sha(p) for p in (TEST,HOOK,Path(__file__),PROJECT/'INTERLEAVING.md')}
            original=frozen.SOURCE.read_text();generated=out.with_name('publication_instrumented.c')
            with generated.open('x') as f:f.write(instrument(original))
            assert reconstruct(generated.read_text())==original
            report['instrumentation']=dict(path=str(generated),sha256=sha(generated),reconstruction_exact=True,
                source_sha256=sha(frozen.SOURCE),anchors=[dict(anchor=a,point=p) for a,p in ANCHORS])
            with tempfile.TemporaryDirectory(prefix='loom-interleavings350-') as temp:
                groups=(('original','address,undefined',frozen.UNIT,frozen.SOURCE,frozen.TEST),
                    ('original','thread',frozen.THREAD,frozen.SOURCE,frozen.TEST),
                    ('controlled','address,undefined',EXPECTED,generated,TEST),
                    ('controlled','thread',EXPECTED,generated,TEST))
                for family,sanitizer,names,source,test in groups:
                    binary=Path(temp)/(family+'-'+sanitizer.replace(',','-'))
                    command=['/usr/bin/clang','-std=c11','-Wall','-Wextra','-Werror','-g','-O1','-pthread',
                        '-fsanitize='+sanitizer,'-I'+str(frozen.INCLUDE),'-I'+str(PROJECT/'tests'),
                        str(source),str(test),'-o',str(binary)]
                    run(family+'/'+sanitizer+'/compile',command)
                    for name in names:
                        receipt=run(family+'/'+sanitizer+'/'+name,[binary,name])
                        wanted=expected_output(name) if family=='controlled' else 'PASS '+name+'\n'
                        assert receipt['output']==wanted,name+' coverage/output mismatch; no retry'
                        report['scenarios'].append(dict(family=family,name=name,sanitizer=sanitizer))
            assert all(sha(p)==h for p,h in PINS.items())
            assert all(sha(PROJECT/p)==h for p,h in report['sources'].items())
            assert sha(generated)==report['instrumentation']['sha256']
            report['passed']=report['scenarios']==expected_scenarios() and len(report['receipts'])==30
        except Exception as e:report.update(exception_class=type(e).__name__,detail=str(e),failed_stage=stage)
        finally:
            report['actual_scenario_executions']=len(report['scenarios'])
            report['seconds']=time.monotonic()-started
            json.dump(report,stream,ensure_ascii=False,indent=2)
    print('350 PASS='+str(report['passed'])+'; SCENARIO_RUNS='+str(len(report['scenarios']))+
        '; CONTROLLED_SCHEDULES=7 x 2; ORIGINAL_REGRESSION=12; NO SDK COMPILE; NOT WIRED; DEVICE0; RUNTIME_NOT_READY',flush=True)
    return 0 if report['passed'] else 1
if __name__=='__main__':raise SystemExit(main())
