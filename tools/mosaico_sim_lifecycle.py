#!/usr/bin/env python3
"""Build a separately labelled, patched ESP-Claw WASM with real LVGL tests.

Does not replace the downloaded official four assets, mount production data,
contact a device, execute a browser, or change shell/global SDK configuration.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / 'firmware/.build-cache/wasm-lifecycle-01'
SOURCE_REF = '62aaeed7de8f3055615448620dd00ed39fd6af13'
PATCH = ROOT / 'tools/mosaico_patches/wasm-display-release-01.patch'
HARNESS = ROOT / 'tools/mosaico_sim_lifecycle_test.c'
REL = Path('tools/lua_lvgl_web_sim/sim/sim_esp_compat.c')
FILES = ('esp_claw_sim.html', 'esp_claw_sim.js', 'esp_claw_sim.wasm', 'esp_claw_sim.data')

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def save(path, value):
    with path.open('x') as stream:
        json.dump(value, stream, indent=2)

def run(args, *, cwd=None, env=None, seconds=120, expect=0):
    print('RUN ' + json.dumps([str(a) for a in args]), flush=True)
    result = subprocess.run([str(a) for a in args], cwd=cwd, env=env, timeout=seconds,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    print(result.stdout, end='', flush=True)
    if expect is not None and result.returncode != expect:
        raise RuntimeError('command exit ' + str(result.returncode))
    return result

def build(directory):
    directory = directory.absolute()
    if directory.exists() or any(p.is_symlink() for p in (directory, *directory.parents)):
        raise ValueError('fresh non-symlink output directory required')
    if not directory.is_relative_to(ROOT / 'firmware/.build-cache'):
        raise ValueError('build must stay in private project cache')
    sdk = CACHE / 'emsdk'
    em = sdk / 'upstream/emscripten'
    assert (em/'emcc').is_file(), 'prepare the explicit SDK first'
    assert json.loads((sdk/'emscripten-releases-tags.json').read_text())['releases']['6.0.13'] == 'eb132757325583b787fe9414b09afea9442b72ad'
    directory.mkdir()
    source = directory / 'source'
    source.mkdir()
    archive = CACHE / 'official-source.tar'
    save(directory/'inputs.json', dict(source_ref=SOURCE_REF, archive_sha256=sha(archive),
                                      patch_sha256=sha(PATCH), harness_sha256=sha(HARNESS)))
    run(['/usr/bin/tar', '-xf', archive, '-C', source], seconds=30)
    original = (source/REL).read_bytes()
    assert original == (CACHE/'source'/REL).read_bytes()
    # An exact fixed-source patch, not a best-effort string rewrite.
    run(['/usr/bin/patch', '-t', '-N', '-C', '-F0', '-p1', '-i', PATCH], cwd=source)
    run(['/usr/bin/patch', '-t', '-N', '-F0', '-p1', '-i', PATCH], cwd=source)
    assert (source/REL).read_bytes() != original
    sim = source/'tools/lua_lvgl_web_sim'
    shutil.copyfile(HARNESS, sim/'lifecycle_test.c')
    shutil.copyfile(CACHE/'source'/REL, sim/'sim/sim_esp_compat_baseline.c')
    # Add two actual LVGL/WASM test targets without changing the upstream
    # simulator's source list, runtime options, log level or asset contents.
    with (sim/'CMakeLists.txt').open('a') as stream:
        stream.write('''
set(ESP_CLAW_SIM_TEST_SOURCES ${ESP_CLAW_SIM_SOURCES})
list(REMOVE_ITEM ESP_CLAW_SIM_TEST_SOURCES sim/esp_claw_sim.c sim/sim_esp_compat.c sim/lua_display_sim.c)
foreach(variant IN ITEMS patched baseline)
  add_executable(lifecycle_${variant} lifecycle_test.c ${ESP_CLAW_SIM_TEST_SOURCES})
  configure_esp_claw_sim_target(lifecycle_${variant})
  if(variant STREQUAL "baseline")
    target_compile_definitions(lifecycle_${variant} PRIVATE BASELINE=1 SIM_COMPAT_SOURCE="sim/sim_esp_compat_baseline.c")
  else()
    target_compile_definitions(lifecycle_${variant} PRIVATE SIM_COMPAT_SOURCE="sim/sim_esp_compat.c")
  endif()
  target_compile_options(lifecycle_${variant} PRIVATE -UNDEBUG)
  set_target_properties(lifecycle_${variant} PROPERTIES SUFFIX ".js"
    LINK_FLAGS "-O3 -s USE_SDL=2 -s ENVIRONMENT=node -s EXIT_RUNTIME=1 -s ASSERTIONS=1")
endforeach()
''')
    deps = directory/'deps'; deps.mkdir()
    for name, url, max_bytes in [
        ('lvgl', 'https://codeload.github.com/lvgl/lvgl/tar.gz/refs/tags/v9.5.0', 100*1024*1024),
        ('lua', 'https://www.lua.org/ftp/lua-5.4.8.tar.gz', 2*1024*1024),
    ]:
        tar = deps/(name+'.tar.gz')
        run(['/usr/bin/curl', '--fail', '--show-error', '--silent', '--location',
             '--proto', '=https', '--proto-redir', '=https', '--max-redirs', '2',
             '--connect-timeout', '8', '--max-time', '90', '--max-filesize', str(max_bytes),
             '--output', tar, url], seconds=95)
        dest = deps/name; dest.mkdir()
        run(['/usr/bin/tar', '-xzf', tar, '--strip-components', '1', '-C', dest], seconds=40)
        save(deps/(name+'.json'), dict(url=url, bytes=tar.stat().st_size, sha256=sha(tar), upstream_signature_verified=False))
    cmake = ROOT/'firmware/.build-cache/idf-tools/tools/cmake/4.0.3/CMake.app/Contents/bin'
    ninja = ROOT/'firmware/.build-cache/idf-tools/tools/ninja/1.12.1'
    env = dict(os.environ)
    env['PATH'] = os.pathsep.join(map(str, [em, cmake, ninja, Path('/Users/sisu/.local/bin')])) + os.pathsep + env['PATH']
    env['EM_CONFIG'] = str(sdk/'.emscripten')
    run([em/'emcc', '--version'], env=env)
    build_dir = directory/'build'
    run([em/'emcmake', cmake/'cmake', '-S', sim, '-B', build_dir, '-G', 'Ninja',
         '-DCMAKE_BUILD_TYPE=Release', '-DFETCHCONTENT_SOURCE_DIR_LVGL='+str(deps/'lvgl'),
         '-DFETCHCONTENT_SOURCE_DIR_LUA='+str(deps/'lua')], env=env, seconds=60)
    run([em/'embuilder', 'build', 'sdl2'], env=env, seconds=150)
    run([em/'emmake', ninja/'ninja', '-C', build_dir, '-j4', 'esp_claw_sim', 'lifecycle_patched', 'lifecycle_baseline'], env=env, seconds=420)
    node = '/Users/sisu/.local/bin/node'
    baseline = run([node, build_dir/'lifecycle_baseline.js'], env=env, expect=None, seconds=30)
    (directory/'baseline.log').write_text(baseline.stdout)
    assert baseline.returncode != 0 and 'expected_active' in baseline.stdout, 'negative control must fail restore assertion'
    fixed = run([node, build_dir/'lifecycle_patched.js'], env=env, seconds=60)
    (directory/'patched.log').write_text(fixed.stdout)
    assert 'LIFECYCLE_ALL_PASS' in fixed.stdout
    assert 'active screen was deleted' not in fixed.stdout.lower()
    assets = directory/'runtime'; assets.mkdir()
    records = {}
    for name in FILES:
        shutil.copyfile(build_dir/name, assets/name)
        records[name] = dict(bytes=(assets/name).stat().st_size, sha256=sha(assets/name))
    save(assets/'manifest.json', dict(schema=1, kind='locally_built_patched_application_simulator',
        upstream='https://simulator.esp-claw.com', source_ref=SOURCE_REF, hosted_build_commit='unknown',
        locally_built=True, patch_sha256=sha(PATCH), toolchain='Emscripten 6.0.13',
        upstream_signature_verified=False, browser_executed=False, device_verified=False, files=records))
    save(directory/'result.json', dict(status='wasm_built_lifecycle_tests_passed',
         baseline_expected_failure=baseline.returncode, patched_exit=fixed.returncode,
         runtime=str(assets), browser_executed=False, physical_device_operations=0))
    print('WASM_BUILT_REAL_LVGL_LIFECYCLE_PASS_NOT_BROWSER_VERIFIED', flush=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    build(args.directory)

if __name__ == '__main__':
    main()
