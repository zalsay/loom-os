#!/usr/bin/env python3
"""Continue the inspected session194 preparation in a NEW build directory.

The failed source, dependency archive, SDK, and logs are preserved.  Only the
child build environment bypasses proxies; TLS verification is never disabled.
No browser, physical device, production data, or global shell configuration.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('lifecycle_build', ROOT/'tools/mosaico_sim_lifecycle.py')
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)


def files(directory):
    result = {}
    for path in sorted(directory.rglob('*')):
        if path.is_symlink():
            target = os.readlink(path)
            if not path.resolve(strict=True).is_relative_to(directory.resolve()):
                raise ValueError('external source symlink rejected: ' + str(path))
            result[str(path.relative_to(directory))] = 'symlink:' + target
            continue
        if path.is_file():
            result[str(path.relative_to(directory))] = base.sha(path)
    return result


def build(directory):
    directory = directory.absolute()
    if directory.exists() or any(p.is_symlink() for p in (directory, *directory.parents)):
        raise ValueError('fresh non-symlink output required')
    assert directory.is_relative_to(ROOT/'firmware/.build-cache')
    previous = ROOT/'firmware/.build-cache/wasm-lifecycle-build-01'
    recorded = json.loads((previous/'inputs.json').read_text())
    assert recorded == dict(source_ref=base.SOURCE_REF,
        archive_sha256=base.sha(base.CACHE/'official-source.tar'),
        patch_sha256=base.sha(base.PATCH), harness_sha256=base.sha(base.HARNESS))
    original = files(base.CACHE/'source')
    prepared = files(previous/'source')
    relative = 'tools/lua_lvgl_web_sim/'
    changed = {n for n in set(original) | set(prepared) if original.get(n) != prepared.get(n)}
    assert changed == {relative+n for n in (
        'CMakeLists.txt', 'lifecycle_test.c', 'sim/sim_esp_compat.c',
        'sim/sim_esp_compat.c.orig', 'sim/sim_esp_compat_baseline.c')}, changed
    assert prepared[relative+'lifecycle_test.c'] == base.sha(base.HARNESS)
    assert prepared[relative+'sim/sim_esp_compat_baseline.c'] == original[str(base.REL)]
    assert prepared[relative+'sim/sim_esp_compat.c.orig'] == original[str(base.REL)]
    lvgl_record = json.loads((previous/'deps/lvgl.json').read_text())
    assert lvgl_record['sha256'] == base.sha(previous/'deps/lvgl.tar.gz')
    directory.mkdir()
    base.save(directory/'prepared-source.json', prepared)
    base.save(directory/'inputs.json', dict(**recorded,
        continuation_of=str(previous), lvgl=lvgl_record,
        prepared_source_files=len(prepared), helper_sha256=base.sha(Path(__file__))))
    source = directory/'source'
    shutil.copytree(previous/'source', source, symlinks=True)
    assert files(source) == prepared
    # Read-only reverse check proves the exact patch is present, with no fuzz.
    base.run(['/usr/bin/patch', '-t', '-R', '-C', '-F0', '-p1', '-i', base.PATCH], cwd=source)
    deps = directory/'deps'; deps.mkdir()
    lua_tar = deps/'lua.tar.gz'
    url = 'https://www.lua.org/ftp/lua-5.4.8.tar.gz'
    base.run(['/usr/bin/curl', '--noproxy', '*', '--http1.1', '--fail', '--show-error',
        '--silent', '--location', '--proto', '=https', '--proto-redir', '=https',
        '--max-redirs', '2', '--connect-timeout', '8', '--max-time', '45',
        '--max-filesize', str(2*1024*1024), '--output', lua_tar, url], seconds=50)
    lua = deps/'lua'; lua.mkdir()
    base.run(['/usr/bin/tar', '-xzf', lua_tar, '--strip-components', '1', '-C', lua])
    assert '#define LUA_VERSION_RELEASE\t"8"' in (lua/'src/lua.h').read_text()
    base.save(deps/'lua.json', dict(url=url, bytes=lua_tar.stat().st_size,
        sha256=base.sha(lua_tar), upstream_signature_verified=False, tls_verified=True))
    sdk = base.CACHE/'emsdk'; em = sdk/'upstream/emscripten'
    cmake = ROOT/'firmware/.build-cache/idf-tools/tools/cmake/4.0.3/CMake.app/Contents/bin'
    ninja = ROOT/'firmware/.build-cache/idf-tools/tools/ninja/1.12.1'
    python = ROOT/'firmware/.build-cache/idf-tools/python_env/idf6.2_py3.12_env/bin'
    env = {k:v for k,v in os.environ.items() if k.lower() not in (
        'http_proxy', 'https_proxy', 'all_proxy', 'no_proxy')}
    env['NO_PROXY'] = '*'
    env['PATH'] = os.pathsep.join(map(str,[python,em,cmake,ninja,Path('/Users/sisu/.local/bin')]))+os.pathsep+env['PATH']
    env['EM_CONFIG'] = str(sdk/'.emscripten')
    base.run([em/'emcc', '--version'], env=env)
    build_dir = directory/'build'
    sim = source/'tools/lua_lvgl_web_sim'
    base.run([em/'emcmake', cmake/'cmake', '-S', sim, '-B', build_dir, '-G', 'Ninja',
        '-DCMAKE_BUILD_TYPE=Release', '-DFETCHCONTENT_SOURCE_DIR_LVGL='+str(previous/'deps/lvgl'),
        '-DFETCHCONTENT_SOURCE_DIR_LUA='+str(lua)], env=env, seconds=60)
    base.run([em/'embuilder', 'build', 'sdl2'], env=env, seconds=150)
    base.run([em/'emmake', ninja/'ninja', '-C', build_dir, '-j4',
        'esp_claw_sim', 'lifecycle_patched', 'lifecycle_baseline'], env=env, seconds=420)
    node = '/Users/sisu/.local/bin/node'
    before = base.run([node, build_dir/'lifecycle_baseline.js'], env=env, expect=None, seconds=30)
    (directory/'baseline.log').write_text(before.stdout)
    assert before.returncode != 0 and 'expected_active' in before.stdout, 'negative control must fail restore assertion'
    after = base.run([node, build_dir/'lifecycle_patched.js'], env=env, seconds=60)
    (directory/'patched.log').write_text(after.stdout)
    assert 'LIFECYCLE_ALL_PASS' in after.stdout
    assert 'active screen was deleted' not in after.stdout.lower()
    assert files(previous/'source') == prepared, 'previous failed source was changed'
    runtime = directory/'runtime'; runtime.mkdir()
    records = {}
    for name in base.FILES:
        shutil.copyfile(build_dir/name, runtime/name)
        records[name] = dict(bytes=(runtime/name).stat().st_size, sha256=base.sha(runtime/name))
    base.save(runtime/'manifest.json', dict(schema=1,
        kind='locally_built_patched_application_simulator', upstream='https://simulator.esp-claw.com',
        source_ref=base.SOURCE_REF, hosted_build_commit='unknown', locally_built=True,
        patch_sha256=base.sha(base.PATCH), toolchain='Emscripten 6.0.13',
        upstream_signature_verified=False, browser_executed=False, device_verified=False, files=records))
    base.save(directory/'result.json', dict(status='wasm_built_lifecycle_tests_passed',
        baseline_expected_failure=before.returncode, patched_exit=after.returncode,
        runtime=str(runtime), browser_executed=False, physical_device_operations=0))
    print('WASM_BUILT_REAL_LVGL_LIFECYCLE_PASS_NOT_BROWSER_VERIFIED', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    build(parser.parse_args().directory)
