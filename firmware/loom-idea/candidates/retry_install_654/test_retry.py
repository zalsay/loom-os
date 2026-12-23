"""Replay the archived HTTP upload with each real SYSTEM and firmware JSON module."""
import inspect, types, tempfile, shutil
from build_retry import BASE, OUT, HERE, Path, prev, extract, original_extract, once
import test_direct as fixture

def run(old):
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp)
        out=d/'out'
        out.mkdir()
        for name in ('loom_system.bin','loom_app.bin','config.html'):
            shutil.copyfile((BASE if old else OUT)/name,out/name)
        harness=d/'open_upload_650'
        harness.mkdir()
        include=(prev.HERE/'test_upload.inc').read_text().replace('org.loom-os.reef.json','org.loom-os.reef.http.json').replace('Drift Reef','Reef HTTP')
        (harness/'test_upload.inc').write_text(include)
        test=(prev.PREV/'inbox_test.lua').read_text()
        test=once(test,'    print("PASS local catalog', (HERE/'retry_test.lua').read_text()+'\n    print("PASS local catalog')
        folder=d/'http_upload_647'
        folder.mkdir()
        (folder/'inbox_test.lua').write_text('OLD_SYSTEM='+str(old).lower()+'\n'+test)
        src=inspect.getsource(fixture.test).replace('649-reef','651-install-650').replace('org.loom-os.reef','org.loom-os.reef.http').replace('Drift Reef','Reef HTTP')
        src=once(src,"deps=HERE.parents[1]","deps=REAL.parents[1]")
        route=types.FunctionType(prev.route.__code__,dict(vars(prev),OUT=out))
        scope=dict(vars(fixture),OUT=out,HERE=harness,REAL=HERE,route=route,extract=original_extract if old else extract)
        exec(src,scope)
        scope['test'](d)

if __name__=='__main__':
    run(True)
    run(False)
