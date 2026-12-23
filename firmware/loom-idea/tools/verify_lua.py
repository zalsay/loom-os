"""Build and run real pinned 32-bit Lua with ASan/UBSan; no mock interpreter."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time
import prepare_lua
import pack_core

PROJECT=Path(__file__).resolve().parents[1]

def lua_stack_limit(defaults=PROJECT/'sdkconfig.defaults'):
    entries=[line.split('=',1)[1] for line in Path(defaults).read_text().splitlines()
        if line.startswith('CONFIG_LUA_MAXSTACK=')]
    if len(entries)!=1 or re.fullmatch(r'[0-9]+',entries[0]) is None or entries[0]!='1000000':
        raise ValueError('Exactly one CONFIG_LUA_MAXSTACK=1000000 default required')
    return int(entries[0])

def main(test_source='tests/test_lua.c',scenarios=13,label='LUA'):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    with args.output.open('x') as output:
        started=time.monotonic()
        pinned=prepare_lua.verify(prepare_lua.DESTINATION)
        stack_limit=lua_stack_limit()
        commands=[]
        def execute(command):
            commands.append(command)
            result=subprocess.run(command,capture_output=True,text=True,timeout=35)
            print(result.stdout+result.stderr,flush=True)
            if result.returncode: raise RuntimeError('Host compile/test failed: '+str(result.returncode))
            return result
        with tempfile.TemporaryDirectory(prefix='loom-real-lua-') as temp:
            temporary=Path(temp).resolve()
            assets=pack_core.generate(temporary/'core_assets')
            includes=['-I'+str(prepare_lua.DESTINATION/'include'),'-I'+str(prepare_lua.DESTINATION/'lua'),
                '-I'+str(PROJECT/'components/loom_lua/include'),'-I'+str(PROJECT/'components/loom_lua'),
                '-I'+str(PROJECT/'components/loom_control/include'),'-I'+str(temporary/'core_assets')]
            flags=['-std=c11','-g','-O1','-fsanitize=address,undefined','-fno-omit-frame-pointer',
                '-DCONFIG_LUA_MAXSTACK='+str(stack_limit)]
            objects=[]
            for i,name in enumerate(('components/loom_lua/loom_lua.c',test_source,'components/loom_control/loom_control.c')):
                obj=temporary/(str(i)+'.o')
                execute(['/usr/bin/clang',*flags,'-Wall','-Wextra','-Werror',*includes,'-c',str(PROJECT/name),'-o',str(obj)])
                objects.append(str(obj))
            binary=temporary/'test-lua'
            execute(['/usr/bin/clang',*flags,*includes,
                *[str(prepare_lua.DESTINATION/n) for n in pinned['library_sources']],
                *objects,'-lm','-o',str(binary)])
            result=execute([str(binary)])
            assert label+'_SCENARIOS_PASS='+str(scenarios) in result.stdout
        assert prepare_lua.verify(prepare_lua.DESTINATION)==pinned
        assert pack_core.pack()[1]==assets
        json.dump(dict(passed=True,scenarios=scenarios,commands=commands,output=result.stdout,core_assets=assets,
            dependency=pinned,config_lua_maxstack=stack_limit,seconds=time.monotonic()-started,device_requests=0,
            runtime_ready=False,hard_preemption=False),output,indent=2)
    print('REAL_'+label+'_HOST_PASS; RUNTIME_NOT_READY; DEVICE0',flush=True)

if __name__=='__main__': main()
