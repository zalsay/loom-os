"""Prepare a new layout-preserving display compile profile; never run a device.

The retained graph is provenance, not the fresh resolver's answer. All overrides
are local and immutable copies. Iris's <3.0 USB requirement selects the already
retained 2.4.0 adapter, not the legacy graph's 3.0.0 adapter. No second Lua engine.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import shutil

from esp_bmgr_py import artifact_check, project_paths

import display_closure as closure
import board_features
import pack_runtime as runtime_assets
from supervise import run

PROJECT, ROOT = closure.PROJECT, closure.ROOT
LEGACY = ROOT/'firmware/.build-cache/builds/2026-11-04-legacy-build-274/source'
SDK = ROOT/'firmware/.build-cache/builds/2026-10-27-native-control-01/esp-idf'
TOOLS = ROOT/'firmware/.build-cache/idf-tools'
HELPER_DIR = TOOLS/'python_env/idf6.2_py3.12_env/lib/python3.12/site-packages/esp_bmgr_py'
HELPER_PINS = {
    'artifact_check': '3ed1f01927ae47ea7ff882f635adb6bd3cfcaecca6877a3c73a61b5156359d72',
    'project_paths': '8e6d8a7f345fce14674c50bb137a086e20074859f275152d107a3e3cf059f97c',
}
REQUIRED_GEN = ('CMakeLists.txt', 'idf_component.yml', 'board_manager.defaults',
    'gen_board_info.c', 'gen_board_periph_config.c', 'gen_board_periph_handles.c',
    'gen_board_device_config.c', 'gen_board_device_handles.c')
USB_TARGET = 'boards/esp_mosaico/components/usb_hs_console/CMakeLists.txt'
USB_ORIGINAL = 'provenance/usb_hs_console.CMakeLists.txt'
USB_TEMPLATE = 'profiles/display/usb_hs_console.CMakeLists.txt'
USB_BEFORE = dict(bytes=235, sha256='86eafc486ff323255208d6b0d53457ff52548a4835a56224b6f0d334a294fe92')
USB_AFTER = dict(bytes=263, sha256='a28e23594dc9add6bbf937bac719b3e42092cc9679e4edc0bccd88b8eb3f7f91')
BOARD = dict(files=19, bytes=69746,
    sha256='098836e67acf23bba47160a564a54c05263679fae9db6c9f965cda6c389fe1b9')
SYSTEM_COMPONENT = 'components/loom_system_assets'
SYSTEM_SOURCE = 'profiles/display/'+SYSTEM_COMPONENT
SYSTEM_VFS_COMPONENT = 'components/loom_system_vfs'
SYSTEM_VFS_SOURCE = 'profiles/display/'+SYSTEM_VFS_COMPONENT
LUA_MODULES = {
    'lua_module_json': ('third-party/esp-claw/components/lua_modules/lua_module_json',
        dict(files=5, bytes=9564,
             sha256='560e14f93a89ba1baa497c10eef46cb1636c668388a1c37a932be32780adeb92')),
    'lua_module_storage': ('third-party/esp-claw/components/lua_modules/lua_module_storage',
        dict(files=6, bytes=20791,
             sha256='924233cab6f8300397560a8d2231bf680da03dca69c51641a8d80032696b0490')),
}
NATIVE = {
    'espressif__esp_tinyusb': ('2.4.0', dict(files=195, bytes=902061,
        sha256='81c1e60339290140ad3de6bdfecc0b0a31de092ca2aafacc643ea042da7dff70')),
    'espressif__mdns': ('1.12.0', dict(files=112, bytes=981316,
        sha256='9845f64b6187d819581c9af459effded8eef1e7893596929211e2ad117a1147a')),
    'espressif__tinyusb': ('0.21.0~6', dict(files=2358, bytes=16454161,
        sha256='71373c6f18b33476624251f4e2f391d3789fa4469a812f8bd62e82a40e07e3fe')),
}

def new_stage(path):
    path = Path(path).absolute()
    if (path != path.resolve() or path.parent != PROJECT/'.deps'
            or not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}', path.name)):
        raise ValueError('Canonical direct child of .deps required')
    if path.exists() or path.is_symlink():
        raise FileExistsError('Consumed stage; no overwrite, resume or retry')
    return path

def component_name(name):
    if not re.fullmatch(r'[A-Za-z0-9_-]+', name) or name in ('.', '..'):
        raise ValueError('Invalid component name')
    if '__' in name:
        namespace, leaf = name.split('__')
        if not namespace or not leaf: raise ValueError('Invalid namespace')
        return namespace+'/'+leaf
    return name

def manifest(selected):
    deps = {'idf': '>=6.2'}
    for name, (path, version) in sorted(selected.items()):
        closure.relative(path)
        deps[component_name(name)] = dict(version=version or '*', override_path='../'+path)
    return dict(dependencies=deps)

def _merge(files, source, destination, expected):
    if closure.inspect_tree(source) != expected:
        raise ValueError('Source changed before preparation')
    for name, fp in expected.items():
        closure.relative(name)
        target = str(Path(destination)/name)
        item = (source/name, fp)
        if target in files and files[target][1] != fp:
            raise ValueError('Overlapping inputs disagree')
        files[target] = item

def _copy(files, destination):
    for name, (source, expected) in sorted(files.items()):
        closure.relative(name)
        if closure.regular(source) != expected: raise ValueError('Input changed before copy')
        target = destination/name
        target.parent.mkdir(parents=True, exist_ok=True)
        with source.open('rb') as src, target.open('xb') as dst:
            shutil.copyfileobj(src, dst)
        if closure.regular(target) != expected or closure.regular(source) != expected:
            raise ValueError('Copy readback mismatch; failed stage retained')

def include_system_provider(files, project):
    source = project/SYSTEM_SOURCE
    _merge(files, source, SYSTEM_COMPONENT, closure.inspect_tree(source))

def include_system_vfs(files, project):
    source = project/SYSTEM_VFS_SOURCE
    _merge(files, source, SYSTEM_VFS_COMPONENT, closure.inspect_tree(source))

def include_lua_modules(files, selected):
    for name, (relative, expected_summary) in LUA_MODULES.items():
        source = LEGACY/relative
        found = closure.inspect_tree(source)
        if closure.tree_summary(found) != expected_summary:
            raise ValueError('Pinned Lua module changed: '+name)
        _merge(files, source, relative, found)
        selected[name] = (relative, '*')

def _console_change(original, patched):
    needle = b'    INCLUDE_DIRS "."\n'
    if (original.count(needle) != 1
            or patched != original.replace(needle, needle+b'    PRIV_REQUIRES esp_timer\n')):
        raise ValueError('Unexpected USB console overlay change')

def console_overlay(files):
    """One fixed, pinned file replacement; retain original bytes outside the graph."""
    if USB_TARGET not in files or USB_ORIGINAL in files:
        raise ValueError('USB overlay target missing or provenance already present')
    source, expected = files[USB_TARGET]
    if closure.regular(source) != USB_BEFORE or expected != USB_BEFORE:
        raise ValueError('USB console original changed or overlay already applied')
    template = PROJECT/USB_TEMPLATE
    if closure.regular(template) != USB_AFTER:
        raise ValueError('USB console overlay template changed')
    _console_change(source.read_bytes(), template.read_bytes())
    files[USB_ORIGINAL] = (source, dict(USB_BEFORE))
    files[USB_TARGET] = (template, dict(USB_AFTER))
    return dict(target=USB_TARGET, original_copy=USB_ORIGINAL, template=USB_TEMPLATE,
        before=dict(USB_BEFORE), after=dict(USB_AFTER), private_dependency='esp_timer')

def verify_console_overlay(stage):
    if (closure.regular(stage/USB_ORIGINAL) != USB_BEFORE
            or closure.regular(stage/USB_TARGET) != USB_AFTER):
        raise ValueError('Prepared USB console overlay changed')
    _console_change((stage/USB_ORIGINAL).read_bytes(), (stage/USB_TARGET).read_bytes())
    return dict(target=USB_TARGET, original_copy=USB_ORIGINAL, template=USB_TEMPLATE,
        before=dict(USB_BEFORE), after=dict(USB_AFTER), private_dependency='esp_timer')

def verify_board_layout(stage):
    """Read-only contract with the real installed Board Manager assist helpers."""
    stage = Path(stage)
    helpers = {}
    for name, module in (('artifact_check', artifact_check), ('project_paths', project_paths)):
        path = Path(module.__file__).resolve()
        if path != HELPER_DIR/(name+'.py'):
            raise ValueError('Unexpected Board Manager helper path')
        fp = closure.regular(path)
        if fp['sha256'] != HELPER_PINS[name]:
            raise ValueError('Board Manager helper changed')
        helpers[name] = fp
    gen = stage/'components/gen_bmgr_codes'
    board = stage/'boards/esp_mosaico'
    if project_paths.gen_bmgr_codes_dir(stage) != gen:
        raise ValueError('Board Manager generated path changed')
    if tuple(artifact_check.REQUIRED_GEN_BMGR_CODE_FILES) != REQUIRED_GEN:
        raise ValueError('Board Manager required artifacts changed')
    missing = artifact_check.list_missing_gen_files(stage)
    if missing:
        raise ValueError('Missing root-level Board Manager artifacts: '+', '.join(missing))
    if (not board.is_dir() or board.resolve() != board
            or not gen.is_dir() or gen.resolve() != gen
            or (gen/'../../boards/esp_mosaico').resolve() != board):
        raise ValueError('Board relative layout changed')
    for name in REQUIRED_GEN:
        closure.regular(gen/name)
    return dict(generated='components/gen_bmgr_codes', board='boards/esp_mosaico',
        board_relative='../../boards/esp_mosaico', required=list(REQUIRED_GEN),
        missing=missing, helpers=helpers)

def verify_board_features(stage):
    gen = stage/'components/gen_bmgr_codes'
    return board_features.inspect_features(
        {n:(gen/n).read_text() for n in board_features.INPUTS},
        (stage/'sdkconfig.defaults').read_text())

def prepare(destination):
    destination = new_stage(destination)
    runtime_binding = runtime_assets.collect(ROOT)
    report = closure.inspect_inputs()
    files, selected = {}, {}
    for name, item in report['components'].items():
        if item['sdk']: continue
        source = ROOT/item['path']
        relative = str(source.relative_to(LEGACY))
        _merge(files, source, relative, item['files'])
        selected[name] = (relative, item['version'])
    board = LEGACY/'boards/esp_mosaico'
    board_files = closure.inspect_tree(board)
    if closure.tree_summary(board_files) != BOARD: raise ValueError('Board tree changed')
    _merge(files, board, 'boards/esp_mosaico', board_files)
    # Keep the legacy 3.0.0 bytes as provenance, but do not select them for Iris.
    for name, (version, summary) in NATIVE.items():
        source = PROJECT/'managed_components'/name
        found = closure.inspect_tree(source)
        if closure.tree_summary(found) != summary: raise ValueError('Native dependency changed: '+name)
        relative = 'native/'+name
        _merge(files, source, relative, found)
        selected[name] = (relative, version)
    control = PROJECT/'components/loom_control'
    _merge(files, control, 'components/loom_control', closure.inspect_tree(control))
    for component in ('loom_owner', 'loom_display', 'loom_storage'):
        source = PROJECT/'components'/component
        _merge(files, source, 'components/'+component, closure.inspect_tree(source))
    include_system_provider(files, PROJECT)
    include_system_vfs(files, PROJECT)
    include_lua_modules(files, selected)
    copies = {'CMakeLists.txt': 'profiles/display/CMakeLists.txt',
        'main/CMakeLists.txt': 'profiles/display/main.CMakeLists.txt',
        'sdkconfig.defaults': 'profiles/display/sdkconfig.defaults', 'partitions.csv': 'partitions.csv'}
    for name in ('main.c', 'loom_rpc.c', 'loom_rpc.h', 'loom_platform.h',
                 'loom_platform_display.c', 'Kconfig.projbuild'):
        copies['main/'+name] = 'main/'+name
    for target, source in copies.items():
        files[target] = (PROJECT/source, closure.regular(PROJECT/source))
    overlay = console_overlay(files)
    features = board_features.inspect_features(
        {n:files['components/gen_bmgr_codes/'+n][0].read_text() for n in board_features.INPUTS},
        files['sdkconfig.defaults'][0].read_text())
    destination.mkdir(mode=0o700)  # One-shot claim. Any failure leaves evidence.
    _copy(files, destination)
    runtime_assets.copy_to(destination / runtime_assets.ASSET_DIR, ROOT, runtime_binding)
    with (destination/'main/idf_component.yml').open('x') as stream:
        json.dump(manifest(selected), stream, indent=2)
    layout = verify_board_layout(destination)
    if verify_console_overlay(destination) != overlay:
        raise ValueError('USB console overlay copy mismatch')
    if verify_board_features(destination) != features:
        raise ValueError('Board feature copy mismatch')
    staged = closure.inspect_tree(destination)
    state = dict(schema=1, pin_sha256=closure.PIN_SHA256, files=staged,
        runtime_assets=runtime_binding,
        board_layout=layout, board_features=features, overlays=[overlay],
        selected={n:dict(path=p, version=v) for n,(p,v) in selected.items()},
        legacy_components=sum(not c['sdk'] for c in report['components'].values()),
        historical_missing_sources=report['missing_sources'],
        idea_graph_resolved=False, compiled=False, linked=False, owner_initialized=False,
        runtime_ready=False, deployment_ready=False, capabilities=0, device_requests=0)
    with (destination/'PREPARED.json').open('x') as stream: json.dump(state, stream, indent=2)
    return state

def validate_stage(stage):
    stage = Path(stage).absolute()
    if stage != stage.resolve() or stage.parent != PROJECT/'.deps':
        raise ValueError('Canonical prepared stage required')
    state = json.loads((stage/'PREPARED.json').read_text())
    actual = closure.inspect_tree(stage)
    actual.pop('PREPARED.json')
    if state['schema'] != 1 or state['pin_sha256'] != closure.PIN_SHA256 or actual != state['files']:
        raise ValueError('Prepared stage changed or already consumed')
    if verify_board_layout(stage) != state.get('board_layout'):
        raise ValueError('Prepared Board Manager contract changed')
    if [verify_console_overlay(stage)] != state.get('overlays'):
        raise ValueError('Prepared USB console overlay metadata changed')
    if verify_board_features(stage) != state.get('board_features'):
        raise ValueError('Prepared board feature metadata changed')
    if runtime_assets.validate_stage(stage / runtime_assets.ASSET_DIR, ROOT) != state.get('runtime_assets'):
        raise ValueError('Prepared SYSTEM asset metadata changed')
    return stage

def plan(stage, output):
    stage = Path(stage).absolute()
    output = Path(output).absolute()
    if stage != stage.resolve() or stage.parent != PROJECT/'.deps':
        raise ValueError('Prepared direct child required')
    if (output != output.resolve() or ROOT not in output.parents or '执行记录' not in output.parts
            or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', output.name)):
        raise ValueError('New bounded repository evidence directory required')
    env = dict(os.environ)
    env.update(IDF_PATH=str(SDK), IDF_TOOLS_PATH=str(TOOLS),
        IDF_PYTHON_ENV_PATH=str(TOOLS/'python_env/idf6.2_py3.12_env'),
        IDF_COMPONENT_CACHE_PATH=str(stage/'component-cache'), IDF_COMPONENT_MANAGER='1',
        IDF_COMPONENT_CHECK_NEW_VERSION='0', IDF_CCACHE_ENABLE='0', CCACHE_DISABLE='1',
        ESP_BMGR_ASSIST_PREFLIGHT='2', ESP_BOARD_MANAGER_SKIP_GEN_CHECK='0',
        ESP_BOARD_MANAGER_SKIP_SDKCONFIG_CHECK='0',
        PYTHONDONTWRITEBYTECODE='1')
    env['PATH'] = str(TOOLS/'python_env/idf6.2_py3.12_env/bin')+os.pathsep+env.get('PATH','/usr/bin:/bin')
    policy = '(version 1)(allow default)(deny network*)(deny file-write* (subpath '+json.dumps(str(SDK))+'))'
    shell = 'source "$IDF_PATH/export.sh" && exec idf.py -C '+shlex.quote(str(stage))
    shell += ' -B '+shlex.quote(str(stage/'build'))+' -DIDF_TARGET=esp32s31 app partition-table'
    return ['/usr/bin/sandbox-exec','-p',policy,'/bin/bash','--noprofile','--norc','-c',shell], env

def execute(stage, output, *, recording_deadline, timeout=300):
    stage = validate_stage(stage)
    command, env = plan(stage, output)
    if not 0 < timeout <= 300: raise ValueError('Bounded build timeout required')
    output = Path(output).absolute()
    output.mkdir(mode=0o700)
    (stage/'BUILD.ATTEMPT').open('x').close()
    return run(command, cwd=stage, env=env, log_path=output/'build.log',
        receipt_path=output/'process-receipt.json', timeout=timeout,
        recording_deadline=recording_deadline, term_grace=3, kill_grace=3, reserve=15)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare', required=True, type=Path)
    parser.add_argument('--report', required=True, type=Path)
    args = parser.parse_args()
    output = args.report.absolute()
    if output != output.resolve(): raise ValueError('Canonical report required')
    with output.open('x') as stream:
        try: state = prepare(args.prepare)
        except Exception as error:
            json.dump(dict(status='failed', exception_class=type(error).__name__, detail=str(error),
                runtime_ready=False, deployment_ready=False, device_requests=0), stream, indent=2)
            raise
        json.dump(state, stream, indent=2)
    print('DISPLAY_PROFILE_PREPARED; LEGACY45; IRIS_USB2.4.0; SINGLE_LUA; CAPABILITIES0; DEVICE0')

if __name__ == '__main__': main()
