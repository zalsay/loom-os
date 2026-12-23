#!/usr/bin/env python3
"""Retest cached real WASM code with a corrected, separate C harness.

All new objects, executables, raw logs and assets go to a fresh directory.
Existing source, objects, wasm assets and failed results are not overwritten.
"""
import argparse, hashlib, importlib.util, json, os, shlex, shutil, subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
ORIGINAL=ROOT/'firmware/.build-cache/wasm-lifecycle-build-02'
spec=importlib.util.spec_from_file_location('lifecycle_build', ROOT/'tools/mosaico_sim_lifecycle.py')
base=importlib.util.module_from_spec(spec); spec.loader.exec_module(base)
HARNESS=ROOT/'tools/mosaico_sim_lifecycle_test_v2.c'

def commands(target):
    ninja=ROOT/'firmware/.build-cache/idf-tools/tools/ninja/1.12.1/ninja'
    return subprocess.check_output([str(ninja),'-C',str(ORIGINAL/'build'),'-t','commands',target],text=True).splitlines()

def run(args,env,directory,name,expected=0):
    print('RUN '+json.dumps(list(map(str,args))),flush=True)
    result=subprocess.run(list(map(str,args)),cwd=ORIGINAL/'build',env=env,
        stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=90)
    (directory/(name+'.log')).write_text(result.stdout)
    for line in result.stdout.splitlines():
        print(line if len(line)<500 else '[generated long line preserved in '+name+'.log]',flush=True)
    if expected is not None: assert result.returncode==expected,(name,result.returncode)
    return result

def check(directory):
    directory=directory.absolute()
    assert not directory.exists() and directory.is_relative_to(ROOT/'firmware/.build-cache')
    assert not any(p.is_symlink() for p in (directory,*directory.parents))
    directory.mkdir()
    original_assets={n:base.sha(ORIGINAL/'build'/n) for n in base.FILES}
    original_harness=ORIGINAL/'source/tools/lua_lvgl_web_sim/lifecycle_test.c'
    original_c=original_harness.read_text()
    expected=original_c.replace('int rc = luaL_dostring(L, script);',
        '/* luaL_dostring uses logical OR, so it collapses all errors to 1.\n'
        '     * Preserve the actual Lua status; do not weaken the error assertion. */\n'
        '    int rc = luaL_loadstring(L, script);\n'
        '    if (rc == LUA_OK) rc = lua_pcall(L, 0, LUA_MULTRET, 0);')
    assert HARNESS.read_text()==expected, 'only preserve-actual-status fixture correction allowed'
    base.save(directory/'inputs.json',dict(assets=original_assets,
        original_harness_sha256=base.sha(original_harness), harness_v2_sha256=base.sha(HARNESS),
        patch_sha256=base.sha(base.PATCH), source_ref=base.SOURCE_REF))
    sdk=base.CACHE/'emsdk'
    env=dict(os.environ)
    env['PATH']=str(ROOT/'firmware/.build-cache/idf-tools/python_env/idf6.2_py3.12_env/bin')+os.pathsep+env['PATH']
    env['EM_CONFIG']=str(sdk/'.emscripten')
    statuses={}
    for variant in ('baseline','patched'):
        old_object='CMakeFiles/lifecycle_'+variant+'.dir/lifecycle_test.c.o'
        new_object=directory/(variant+'.o')
        args=shlex.split(commands(old_object)[-1])
        args[args.index('-o')+1]=str(new_object)
        args[args.index('-c')+1]=str(HARNESS)
        for flag in ('-MF','-MT'):
            i=args.index(flag); del args[i:i+2]
        args.remove('-MD')
        run(args,env,directory,variant+'-compile')
        args=shlex.split(commands('lifecycle_'+variant+'.js')[-1])
        assert args[:2]==[':','&&'] and args[-2:]==['&&',':']
        args=args[2:-2]
        assert args.count(old_object)==1
        args[args.index(old_object)]=str(new_object)
        target=directory/('lifecycle_'+variant+'.js')
        args[args.index('-o')+1]=str(target)
        run(args,env,directory,variant+'-link')
        result=run(['/Users/sisu/.local/bin/node',target],env,directory,variant,expected=None)
        statuses[variant]=result.returncode
        if variant=='baseline':
            assert result.returncode!=0 and 'expected_active' in result.stdout
        else:
            assert result.returncode==0 and 'LIFECYCLE_ALL_PASS' in result.stdout
            assert 'active screen was deleted' not in result.stdout.lower()
    assert all(base.sha(ORIGINAL/'build'/n)==h for n,h in original_assets.items())
    runtime=directory/'runtime'; runtime.mkdir()
    records={}
    for name in base.FILES:
        shutil.copyfile(ORIGINAL/'build'/name,runtime/name)
        records[name]=dict(bytes=(runtime/name).stat().st_size,sha256=base.sha(runtime/name))
    base.save(runtime/'manifest.json',dict(schema=1,kind='locally_built_patched_application_simulator',
        upstream='https://simulator.esp-claw.com',source_ref=base.SOURCE_REF,hosted_build_commit='unknown',
        locally_built=True,patch_sha256=base.sha(base.PATCH),toolchain='Emscripten 6.0.13',
        harness_v2_sha256=base.sha(HARNESS),upstream_signature_verified=False,
        browser_executed=False,device_verified=False,files=records))
    base.save(directory/'result.json',dict(status='wasm_built_real_lifecycle_tests_passed',
        statuses=statuses,runtime=str(runtime),browser_executed=False,physical_device_operations=0))
    print('WASM_REAL_LIFECYCLE_ALL_PASS_NOT_BROWSER_VERIFIED',flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('directory',type=Path)
    check(parser.parse_args().directory)
