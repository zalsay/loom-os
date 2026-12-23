"""Build a fresh copy of sealed display-board-338; never install or run it.

The 45 historical components are source provenance, not a minimal fresh graph.
Only two generated text files are relocated; their exact originals are retained.
"""
import argparse
import json
import math
from pathlib import Path

import yaml

import display_board as board
import display_closure as closure
import display_profile as profile
import pack_runtime as runtime_assets
import nand_contract
from supervise import run

PROJECT, ROOT = profile.PROJECT, profile.ROOT
GENERATED = PROJECT/'.deps/display-board-338'
GEN = 'components/gen_bmgr_codes'
LOCAL = {
    'usb_hs_console': '../../boards/esp_mosaico/components/usb_hs_console',
    'mosaico_boot_splash': '../mosaico_boot_splash',
    'mosaico_bsp_bmgr_bridge': '../../boards/esp_mosaico/components/mosaico_bsp_bmgr_bridge',
}
RELOCATED = ('CMakeLists.txt', 'idf_component.yml')
NAND = 'vendor/loom_frozen_components/espressif__spi_nand_flash'


def verify_nand(stage):
    return nand_contract.inspect(stage/'boards/esp_mosaico/setup_nand_flash.c',
        stage/NAND, stage/'sdkconfig.defaults')


def relocate(name, original, source, destination):
    """Exact reviewed path substitutions, no regeneration or registry changes."""
    old_board = str(source/'boards/esp_mosaico')
    text = original.decode('utf-8')
    if name == 'CMakeLists.txt':
        needle = 'message(STATUS "Board Path: '+old_board+'")'
        if text.count(needle) != 1: raise ValueError('Unexpected generated Board Path')
        changed = text.replace(needle, 'message(STATUS "Board Path: '+str(destination/'boards/esp_mosaico')+'")')
    elif name == 'idf_component.yml':
        before = yaml.safe_load(text)
        if set(before) != {'dependencies'} or set(before['dependencies']) != set(board.DEPENDENCIES):
            raise ValueError('Generated dependency set changed')
        changed = text
        for component, relative in LOCAL.items():
            value = before['dependencies'][component]
            expected = old_board+('/../../components/mosaico_boot_splash' if component == 'mosaico_boot_splash' else '/components/'+component)
            if value != {'path': expected} or text.count(expected) != 1:
                raise ValueError('Unexpected generated local dependency')
            changed = changed.replace(expected, relative)
        after = yaml.safe_load(changed)
        for component in board.DEPENDENCIES:
            expected = {'path': LOCAL[component]} if component in LOCAL else before['dependencies'][component]
            if after['dependencies'][component] != expected: raise ValueError('Registry constraint changed')
    else: raise ValueError('Unreviewed relocation target')
    if str(source) in changed: raise ValueError('Stale generated stage reference')
    return changed.encode('utf-8')


def inputs():
    result = board.validate_result(GENERATED)
    generated_files = closure.inspect_tree(GENERATED)
    report = closure.inspect_inputs()
    files, selected = {}, {}
    for name, item in report['components'].items():
        if item['sdk']: continue
        source = ROOT/item['path']
        relative = str(source.relative_to(profile.LEGACY))
        if name != 'gen_bmgr_codes':
            profile._merge(files, source, relative, item['files'])
        selected[name] = (relative, item['version'])
    for relative in ('boards/esp_mosaico', GEN):
        source = GENERATED/relative
        profile._merge(files, source, relative, closure.inspect_tree(source))
    for name, (version, expected) in profile.NATIVE.items():
        source = PROJECT/'managed_components'/name
        actual = closure.inspect_tree(source)
        if closure.tree_summary(actual) != expected: raise ValueError('Native dependency changed: '+name)
        relative = 'native/'+name
        profile._merge(files, source, relative, actual)
        selected[name] = (relative, version)
    source = PROJECT/'components/loom_control'
    profile._merge(files, source, 'components/loom_control', closure.inspect_tree(source))
    for component in ('loom_owner', 'loom_display', 'loom_storage'):
        source = PROJECT/'components'/component
        profile._merge(files, source, 'components/'+component, closure.inspect_tree(source))
    profile.include_system_provider(files, PROJECT)
    profile.include_system_vfs(files, PROJECT)
    profile.include_lua_modules(files, selected)
    copies = {'CMakeLists.txt':'profiles/display/CMakeLists.txt',
        'main/CMakeLists.txt':'profiles/display/main.CMakeLists.txt',
        'sdkconfig.defaults':'profiles/display/sdkconfig.defaults', 'partitions.csv':'partitions.csv'}
    for name in ('main.c', 'loom_rpc.c', 'loom_rpc.h', 'loom_platform.h',
                 'loom_platform_display.c', 'Kconfig.projbuild'):
        copies['main/'+name] = 'main/'+name
    for target, name in copies.items(): files[target] = (PROJECT/name, closure.regular(PROJECT/name))
    overlay = profile.console_overlay(files)
    nand_contract.inspect(files['boards/esp_mosaico/setup_nand_flash.c'][0],
        files[NAND+'/Kconfig'][0].parent, files['sdkconfig.defaults'][0])
    binding = dict(path=str(GENERATED.relative_to(ROOT)), files=generated_files, result=result)
    return files, selected, report, overlay, binding


def verify_relocations(stage, binding, overlays):
    expected = []
    source = ROOT/binding['path']
    if source != GENERATED: raise ValueError('Unexpected generated source binding')
    if closure.inspect_tree(source) != binding['files'] or board.validate_result(source) != binding['result']:
        raise ValueError('Sealed generated source changed')
    for name in RELOCATED:
        target = GEN+'/'+name
        original = 'provenance/generated-338/'+name
        before = closure.regular(source/target)
        if closure.regular(stage/original) != before: raise ValueError('Relocation original changed')
        changed = relocate(name, (stage/original).read_bytes(), source, stage)
        if (stage/target).read_bytes() != changed: raise ValueError('Relocation bytes changed')
        expected.append(dict(target=target, original_copy=original, before=before, after=closure.regular(stage/target)))
    if expected != overlays: raise ValueError('Relocation metadata changed')
    return expected


def prepare(destination):
    destination = profile.new_stage(destination)
    runtime_binding = runtime_assets.collect(ROOT)
    files, selected, report, overlay, binding = inputs()
    relocated = {}
    for name in RELOCATED:
        target = GEN+'/'+name
        source, fp = files.pop(target)
        relocated[target] = relocate(name, source.read_bytes(), GENERATED, destination)
        files['provenance/generated-338/'+name] = (source, fp)
    destination.mkdir(mode=0o700)
    profile._copy(files, destination)
    runtime_assets.copy_to(destination / runtime_assets.ASSET_DIR, ROOT, runtime_binding)
    relocation = []
    for target, body in relocated.items():
        with (destination/target).open('xb') as stream: stream.write(body)
        original = 'provenance/generated-338/'+Path(target).name
        relocation.append(dict(target=target, original_copy=original,
            before=closure.regular(destination/original), after=closure.regular(destination/target)))
    with (destination/'main/idf_component.yml').open('x') as stream:
        json.dump(profile.manifest(selected), stream, indent=2)
    (destination/'tmp').mkdir()
    state = dict(schema=1, pin_sha256=closure.PIN_SHA256, files=closure.inspect_tree(destination),
        board_layout=profile.verify_board_layout(destination),
        board_features=profile.verify_board_features(destination), overlays=[overlay],
        nand_contract=verify_nand(destination),
        generated_source=binding, runtime_assets=runtime_binding, relocations=relocation,
        selected={n:dict(path=p,version=v) for n,(p,v) in selected.items()},
        legacy_components=sum(not c['sdk'] for c in report['components'].values()),
        historical_missing_sources=report['missing_sources'],
        idea_graph_resolved=False, compiled=False, linked=False, owner_initialized=False,
        runtime_ready=False, deployment_ready=False, capabilities=0, device_requests=0)
    verify_relocations(destination, binding, relocation)
    board.write_json(destination/'PREPARED.json', state)
    validate_stage(destination)
    return state


def validate_stage(stage):
    stage = profile.validate_stage(stage)
    state = json.loads((stage/'PREPARED.json').read_text())
    verify_relocations(stage, state['generated_source'], state['relocations'])
    if verify_nand(stage) != state.get('nand_contract'):
        raise ValueError('Prepared NAND contract metadata changed')
    root = stage/'boards/esp_mosaico'
    if sorted(p.name for p in root.glob('*.c')) != ['setup_device.c','setup_nand_flash.c']:
        raise ValueError('Unselected board translation unit')
    if (root/'sdkconfig.defaults.board').exists(): raise ValueError('Full legacy board defaults forbidden')
    if state['board_features']['required'] != list(board.REQUIRED): raise ValueError('Display feature set changed')
    if state['capabilities'] != 0 or state['device_requests'] != 0 or any(state[k] for k in
            ('idea_graph_resolved','compiled','linked','owner_initialized','runtime_ready','deployment_ready')):
        raise ValueError('Prepared readiness metadata changed')
    return stage


def plan(stage, output):
    command, env = profile.plan(stage, output)
    output = Path(output).absolute()
    if output.exists(): raise FileExistsError('Consumed build evidence; no retry')
    command[2] = '(version 1)(allow default)(deny network*)(deny file-write* (subpath '+json.dumps(str(ROOT))+'))'
    command[2] += '(allow file-write* (subpath '+json.dumps(str(Path(stage).absolute()))+'))'
    env['TMPDIR'] = str(Path(stage)/'tmp')
    return command, env


def execute(stage, output, *, recording_deadline, timeout=300):
    if isinstance(timeout,bool) or not isinstance(timeout,(int,float)) or not math.isfinite(timeout) or not 0 < timeout <= 300:
        raise ValueError('Bounded build timeout required')
    stage = validate_stage(stage)
    command, env = plan(stage, output)
    output = Path(output).absolute()
    output.mkdir(mode=0o700)
    (stage/'BUILD.ATTEMPT').open('x').close()
    return run(command, cwd=stage, env=env, log_path=output/'build.log',
        receipt_path=output/'process-receipt.json', timeout=timeout,
        recording_deadline=recording_deadline, term_grace=3, kill_grace=3, reserve=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare',required=True,type=Path)
    parser.add_argument('--report',required=True,type=Path)
    args = parser.parse_args()
    output = args.report.absolute()
    if output != output.resolve(): raise ValueError('Canonical report required')
    with output.open('x') as stream:
        try: state = prepare(args.prepare)
        except Exception as error:
            json.dump(dict(status='failed',exception_class=type(error).__name__,detail=str(error),
                runtime_ready=False,deployment_ready=False,device_requests=0),stream,indent=2)
            raise
        json.dump(state,stream,indent=2)
    print('DISPLAY_BUILD_PREPARED; SEALED338; RELOCATIONS2; USB_TIMER; CAPABILITIES0; DEVICE0')


if __name__ == '__main__': main()
