"""Generate a new display-only board, not an IDF build or device operation.

The retained generator modifies its own Kconfig files. Run only its verified
copy, once, with all writes outside the new stage and network access denied.
Registry dependencies remain unresolved until a separately reviewed build.
"""
import argparse
import json
import math
from pathlib import Path
import re
import sys

import yaml

import board_features
import display_closure as closure
import display_profile as profile
from supervise import run

PROJECT, ROOT, LEGACY, SDK = profile.PROJECT, profile.ROOT, profile.LEGACY, profile.SDK
SELECTION = PROJECT/'profiles/display/board-selection.json'
DEVICES = ('usb_hs_console', 'lcd_power_ctrl', 'display_lcd', 'lcd_touch', 'nand_flash')
PERIPHERALS = ('i2c_master', 'spi_display', 'gpio_lcd_en')
BOARD_FILES = ('setup_device.c', 'setup_nand_flash.c', 'setup_nand_flash.h', 'board_info.yaml')
LOCAL_COMPONENTS = ('usb_hs_console', 'mosaico_bsp_bmgr_bridge')
DEPENDENCIES = ('usb_hs_console', 'espressif/esp_lcd_co5300', 'mosaico_boot_splash',
    'espressif/esp_lcd_touch_cst9220', 'espressif/spi_nand_flash',
    'joltwallet/littlefs', 'mosaico_bsp_bmgr_bridge')
BAD = re.compile(r'audio_codec|dev_button|dev_camera|ledc|battery_monitor|imu_sensor|magnetometer', re.I)
REQUIRED = tuple(sorted('ESP_BOARD_'+s+'_SUPPORT' for s in (
    'PERIPH_GPIO', 'PERIPH_I2C', 'PERIPH_SPI', 'DEV_CUSTOM', 'DEV_DISPLAY_LCD',
    'DEV_LCD_TOUCH', 'DEV_POWER_CTRL', 'DEV_DISPLAY_LCD_SUB_SPI',
    'DEV_LCD_TOUCH_SUB_I2C', 'DEV_POWER_CTRL_SUB_GPIO')))


def write_json(path, value):
    with Path(path).open('x') as stream:
        json.dump(value, stream, indent=2, sort_keys=True)


def selection(path=SELECTION):
    closure.regular(path)
    data = json.loads(Path(path).read_text())
    if data != dict(schema=1, board='esp_mosaico', devices=list(DEVICES), peripherals=list(PERIPHERALS)):
        raise ValueError('Exact reviewed board selection required')
    return data


def select_document(text, kind, names):
    data = yaml.safe_load(text)
    if not isinstance(data, dict) or set(data) != {'version', kind}:
        raise ValueError('Expected versioned board document')
    entries = data[kind]
    if not isinstance(entries, list) or any(not isinstance(e, dict) or not isinstance(e.get('name'), str) for e in entries):
        raise ValueError('Named board entries required')
    found = [e['name'] for e in entries]
    if len(set(found)) != len(found): raise ValueError('Duplicate board entry')
    chosen = [e for e in entries if e['name'] in names]
    if tuple(e['name'] for e in chosen) != tuple(names):
        raise ValueError('Missing or reordered board selection')
    return dict(version=data['version'], **{kind:chosen})


def check_references(devices, peripherals):
    names = {p['name'] for p in peripherals['peripherals']}
    for device in devices['devices']:
        for ref in device.get('peripherals', []):
            if ref['name'] not in names: raise ValueError('Unresolved selected peripheral')
    deps = {}
    for device in devices['devices']:
        for name, value in device.get('dependencies', {}).items():
            if name in deps: raise ValueError('Duplicate selected dependency')
            deps[name] = value
    if tuple(deps) != DEPENDENCIES: raise ValueError('Selected dependency set changed')
    return deps


def inputs():
    selected = selection()
    board = LEGACY/'boards/esp_mosaico'
    tree = closure.inspect_tree(board)
    if closure.tree_summary(tree) != profile.BOARD: raise ValueError('Retained board changed')
    files, provenance = {}, dict(board=tree, components={})
    for name in BOARD_FILES:
        files['boards/esp_mosaico/'+name] = (board/name, tree[name])
    for component in LOCAL_COMPONENTS:
        prefix = 'components/'+component+'/'
        for name, fp in tree.items():
            if name.startswith(prefix): files['boards/esp_mosaico/'+name] = (board/name, fp)
        if not any(n.startswith('boards/esp_mosaico/'+prefix) for n in files):
            raise ValueError('Missing selected local component')
    pins = closure.load_pins()['nodes']
    for component, target in (('espressif__esp_board_manager', 'vendor/esp_board_manager'),
                              ('mosaico_boot_splash', 'components/mosaico_boot_splash')):
        node = pins[component]
        source = ROOT/node['path']
        actual = closure.inspect_tree(source)
        if closure.tree_summary(actual) != node['tree']:
            raise ValueError('Pinned component changed: '+component)
        profile._merge(files, source, target, actual)
        provenance['components'][component] = dict(path=node['path'], tree=node['tree'])
    docs = {}
    for kind, names in (('devices', DEVICES), ('peripherals', PERIPHERALS)):
        docs[kind] = select_document((board/('board_'+kind+'.yaml')).read_text(), kind, names)
    check_references(docs['devices'], docs['peripherals'])
    for target, source in (('sdkconfig.defaults', 'profiles/display/sdkconfig.defaults'),
                           ('provenance/board-selection.json', 'profiles/display/board-selection.json')):
        files[target] = (PROJECT/source, closure.regular(PROJECT/source))
    return files, docs, selected, provenance


def prepare(destination):
    destination = profile.new_stage(destination)
    files, docs, selected, provenance = inputs()  # All checks before claim.
    destination.mkdir(mode=0o700)
    profile._copy(files, destination)
    for kind, document in docs.items():
        write_json(destination/'boards/esp_mosaico'/('board_'+kind+'.yaml'), document)
    # Deliberately not an IDF project: no include(project.cmake), no configure.
    (destination/'main').mkdir()
    with (destination/'CMakeLists.txt').open('x') as stream:
        stream.write('# Board generation only; no configure/build entry point.\n')
    with (destination/'main/CMakeLists.txt').open('x') as stream:
        stream.write('# Inert generator project marker.\n')
    (destination/'tmp').mkdir()
    state = dict(schema=1, pin_sha256=closure.PIN_SHA256, selection=selected,
        provenance=provenance, files=closure.inspect_tree(destination),
        compiled=False, linked=False, registry_resolved=False, owner_initialized=False,
        runtime_ready=False, deployment_ready=False, device_requests=0)
    write_json(destination/'PREPARED.json', state)
    validate_prepared(destination)
    return state


def stage_path(stage):
    stage = Path(stage).absolute()
    if stage != stage.resolve() or stage.parent != PROJECT/'.deps':
        raise ValueError('Canonical direct stage child required')
    return stage


def validate_prepared(stage):
    stage = stage_path(stage)
    closure.regular(stage/'PREPARED.json')
    state = json.loads((stage/'PREPARED.json').read_text())
    actual = closure.inspect_tree(stage)
    actual.pop('PREPARED.json')
    if (state['schema'] != 1 or state['pin_sha256'] != closure.PIN_SHA256
            or state['selection'] != selection() or actual != state['files']):
        raise ValueError('Prepared stage changed or attempt already consumed')
    return stage


def plan(stage, output):
    stage = stage_path(stage)
    output = Path(output).absolute()
    if (output != output.resolve() or ROOT not in output.parents or '执行记录' not in output.parts
            or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', output.name) or output.exists()):
        raise ValueError('New repository evidence directory required')
    policy = '(version 1)(allow default)(deny network*)(deny file-write*)'
    policy += '(allow file-write* (subpath '+json.dumps(str(stage))+') (literal "/dev/null"))'
    command = ['/usr/bin/sandbox-exec', '-p', policy, sys.executable, '-B',
        str(stage/'vendor/esp_board_manager/gen_bmgr_config_codes.py'),
        '--project-dir', str(stage), '-b', 'esp_mosaico', '-c', str(stage/'boards')]
    env = dict(PATH=str(Path(sys.executable).parent)+':/usr/bin:/bin:/usr/sbin', LANG='en_US.UTF-8',
        IDF_PATH=str(SDK), IDF_TOOLS_PATH=str(profile.TOOLS), PROJECT_DIR=str(stage),
        BOARD_CUSTOMER_PATH=str(stage/'boards'), PYTHONDONTWRITEBYTECODE='1',
        TMPDIR=str(stage/'tmp'), ESP_BOARD_MANAGER_SKIP_GEN_CHECK='0',
        ESP_BOARD_MANAGER_SKIP_SDKCONFIG_CHECK='0', ESP_BMGR_ASSIST_PREFLIGHT='2')
    return command, env


def result(stage):
    stage = stage_path(stage)
    state = json.loads((stage/'PREPARED.json').read_text())
    actual = closure.inspect_tree(stage)
    # Generator may mutate its copied vendor; never the selected board inputs.
    for name, fp in state['files'].items():
        if not name.startswith('vendor/esp_board_manager/') and actual.get(name) != fp:
            raise ValueError('Generator changed a selected input: '+name)
    board = stage/'boards/esp_mosaico'
    if sorted(p.name for p in board.glob('*.c')) != ['setup_device.c', 'setup_nand_flash.c']:
        raise ValueError('Unexpected board C translation unit')
    if (board/'sdkconfig.defaults.board').exists(): raise ValueError('Full legacy defaults forbidden')
    gen = stage/'components/gen_bmgr_codes'
    for name in profile.REQUIRED_GEN: closure.regular(gen/name)
    features = board_features.inspect_features({n:(gen/n).read_text() for n in board_features.INPUTS},
        (stage/'sdkconfig.defaults').read_text())
    if features['required'] != list(REQUIRED): raise ValueError('Unexpected generated feature set')
    for filename, names in (('gen_board_device_handles.c', DEVICES),
                            ('gen_board_periph_config.c', PERIPHERALS)):
        text = (gen/filename).read_text()
        if tuple(re.findall(r'\.name\s*=\s*"([^"]+)"', text)) != names:
            raise ValueError('Unexpected generated name order: '+filename)
    periph_handles = (gen/'gen_board_periph_handles.c').read_text()
    if tuple(re.findall(r'\.type\s*=\s*"([^"]+)"', periph_handles)) != ('gpio', 'i2c', 'spi'):
        raise ValueError('Unexpected generated peripheral handle types')
    custom = (gen/'gen_board_device_custom.h').read_text()
    if sorted(re.findall(r'}\s*dev_custom_(\w+)_config_t;', custom)) != ['nand_flash', 'usb_hs_console']:
        raise ValueError('Unexpected custom config types')
    for path in sorted(gen.glob('*')):
        if path.suffix in ('.c', '.h') and BAD.search(path.read_text()):
            raise ValueError('Unselected device in generated code')
    cmake = (gen/'CMakeLists.txt').read_text()
    if 'SRC_DIRS "." "../../boards/esp_mosaico"' not in cmake or re.search(r'\bSRCS\b|target_sources\s*\(', cmake):
        raise ValueError('Generated board source layout changed')
    deps = yaml.safe_load((gen/'idf_component.yml').read_text())['dependencies']
    if set(deps) != set(DEPENDENCIES): raise ValueError('Unexpected generated dependencies')
    local, registry = {}, {}
    for name, value in deps.items():
        paths = {k:v for k,v in value.items() if k in ('path', 'override_path')} if isinstance(value, dict) else {}
        if paths:
            if len(paths) != 1: raise ValueError('Ambiguous local dependency')
            raw = next(iter(paths.values()))
            target = (gen/raw).resolve()
            if stage not in target.parents or not target.is_dir() or '${' in raw:
                raise ValueError('Local dependency escapes or is missing')
            closure.inspect_tree(target)
            local[name] = str(target.relative_to(stage))
        else: registry[name] = value
    expected = dict(usb_hs_console='boards/esp_mosaico/components/usb_hs_console',
        mosaico_boot_splash='components/mosaico_boot_splash',
        mosaico_bsp_bmgr_bridge='boards/esp_mosaico/components/mosaico_bsp_bmgr_bridge')
    if local != expected: raise ValueError('Local dependency targets changed')
    return dict(schema=1, selection=state['selection'], features=features,
        board_sources=['setup_device.c', 'setup_nand_flash.c'], local_dependencies=local,
        registry_dependencies=registry, registry_resolved=False, compiled=False, linked=False,
        owner_initialized=False, runtime_ready=False, deployment_ready=False, device_requests=0)


def execute(stage, output, *, recording_deadline, timeout=60):
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or not 0 < timeout <= 60:
        raise ValueError('Bounded generation timeout required')
    stage = validate_prepared(stage)
    command, env = plan(stage, output)
    output = Path(output).absolute()
    output.mkdir(mode=0o700)
    (stage/'GENERATION.ATTEMPT').open('x').close()
    receipt = run(command, cwd=stage, env=env, log_path=output/'generator.log',
        receipt_path=output/'process-receipt.json', timeout=timeout,
        recording_deadline=recording_deadline, term_grace=3, kill_grace=3, reserve=15)
    if receipt['status'] == 'succeeded':
        data = result(stage)
        write_json(stage/'GENERATED.json', dict(result=data, files=closure.inspect_tree(stage)))
    return receipt


def validate_result(stage):
    stage = stage_path(stage)
    closure.regular(stage/'GENERATED.json')
    data = json.loads((stage/'GENERATED.json').read_text())
    actual = closure.inspect_tree(stage)
    actual.pop('GENERATED.json')
    if actual != data['files'] or result(stage) != data['result']:
        raise ValueError('Generated result changed')
    return data['result']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    output = args.report.absolute()
    if output != output.resolve(): raise ValueError('Canonical report required')
    with output.open('x') as stream:
        try: data = prepare(args.prepare)
        except Exception as error:
            json.dump(dict(status='failed', exception_class=type(error).__name__, detail=str(error)), stream)
            raise
        json.dump(data, stream, indent=2)
    print('DISPLAY_BOARD_PREPARED; DEVICES5; PERIPHERALS3; BUILDS0; DEVICE0')


if __name__ == '__main__': main()
