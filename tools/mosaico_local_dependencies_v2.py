"""Frozen local dependencies, including two explicitly reviewed legacy inputs.

The old lock is provenance, not proof of the effective historical build graph:
esp_video was shadowed by the project stub, and one sensor file was patched.
Only these exact exceptions are accepted. No download or lockfile edits.
"""
import json
from pathlib import Path
import yaml
from tools import mosaico_local_dependencies as base
from tools.mosaico_legacy_build import NATIVE, BUILDS, ROOT, digest

CAM = 'espressif/esp_cam_sensor'
VIDEO = 'espressif/esp_video'
SENSOR = 'sensors/sc101iot/sc101iot.c'
SENSOR_BEFORE = 'f95032ba080bc8517c518bb35479a95dc8d703cb91f21a6a7da73934c1e54e12'
SENSOR_AFTER = 'f7f8f10f3e3be3831caf2d5fcf267645bfff635f4ba5e3c3d8152fb56288aa9e'
VIDEO_PATH = 'third-party/esp-claw/components/common/esp_video'
CACHE_SENSOR = ROOT / 'firmware/.build-cache/idf-component-cache/service_d92d8f1e/espressif__esp_cam_sensor_2.4.0_6504a057'


def component_path(name):
    return VIDEO_PATH if name == VIDEO else 'managed_components/' + name.replace('/', '__')


def sensor_difference(pristine, patched):
    # Registry cache omits .component_hash; managed copy adds it. Its exact
    # content is validated separately against the old locked component hash.
    pristine = {n: h for n, h in pristine.items() if n != '.component_hash'}
    patched = {n: h for n, h in patched.items() if n != '.component_hash'}
    if set(pristine) != set(patched):
        raise ValueError('sensor file inventory changed')
    changes = {n: (pristine[n], patched[n]) for n in pristine if pristine[n] != patched[n]}
    if changes != {SENSOR: (SENSOR_BEFORE, SENSOR_AFTER)}:
        raise ValueError('unreviewed sensor change')
    return changes


def video_stub(directory):
    files = base.inventory(directory)
    if set(files) != {'CMakeLists.txt', 'idf_component.yml'}:
        raise ValueError('unreviewed esp_video stub files')
    if (directory / 'CMakeLists.txt').read_text() != 'idf_component_register()\n':
        raise ValueError('unreviewed esp_video stub CMake')
    manifest = yaml.safe_load((directory / 'idf_component.yml').read_text())
    if manifest != {'dependencies': {'tda-2030/claw_video': {'version': '^2.1', 'public': True}}}:
        raise ValueError('unreviewed esp_video stub manifest')
    return files


def write_overrides(text, components):
    result = yaml.safe_load(base.write_overrides(text, components))
    for entry in result['overrides']:
        for name, spec in entry.items():
            spec['with'][name]['path'] = '../' + component_path(name)
    # Keep all existing main declarations semantically identical.
    return yaml.safe_dump(result, sort_keys=False)


def prepare(source):
    source = Path(source)
    if source.parent.parent != BUILDS or source.name != 'source' or source.is_symlink():
        raise ValueError('expected isolated legacy source')
    report_path = source.parent / 'LOCAL.DEPENDENCIES.json'
    if report_path.exists() or report_path.is_symlink():
        raise ValueError('dependency report already exists')
    native = NATIVE / 'source'
    old_lock = native / 'dependencies.lock'
    if (source / 'dependencies.lock').read_bytes() != old_lock.read_bytes():
        raise ValueError('old lock changed before official solver')
    lock = yaml.safe_load(old_lock.read_text())
    components = base.external_components(lock)
    from idf_component_tools.hash_tools.validate import validate_hash_eq_hashfile, validate_hashfile_eq_hashdir, validate_hash_eq_hashdir
    records = {}
    for name, data in sorted(components.items()):
        relative = component_path(name)
        original, target = native / relative, source / relative
        files = base.inventory(original)
        if base.inventory(target) != files:
            raise ValueError('copy differs: ' + name)
        integrity = 'official_hash_and_checksums_verified'
        if name == VIDEO:
            video_stub(original)
            integrity = 'existing_local_stub_not_registry_esp_video'
        else:
            validate_hash_eq_hashfile(original, data['component_hash'])
            if name == CAM:
                validate_hash_eq_hashdir(CACHE_SENSOR, data['component_hash'])
                validate_hashfile_eq_hashdir(CACHE_SENSOR)
                sensor_difference(base.inventory(CACHE_SENSOR), files)
                integrity = 'pristine_cache_verified_exact_preexisting_sensor_patch_retained'
            else:
                validate_hashfile_eq_hashdir(original)
        records[name] = dict(relative=relative, origin=data['source'], locked_version=data['version'],
                             component_hash=data['component_hash'], integrity=integrity, files=files)
    path = source / 'main/idf_component.yml'
    if path.is_symlink() or path.read_bytes() != (native / 'main/idf_component.yml').read_bytes():
        raise ValueError('main manifest drift')
    before = digest(path)
    path.write_text(write_overrides(path.read_text(), components))
    report = dict(schema=2, old_lock_sha256=digest(old_lock), main_manifest_before=before,
                  main_manifest_after=digest(path), components=records, component_count=len(records),
                  manager_enabled=True, lock_manually_edited=False, deployment_ready=False,
                  exceptions=[CAM + ': exact one-file preexisting patch; not pristine registry source',
                              VIDEO + ': historical project-local empty wrapper to claw_video'])
    with report_path.open('x') as stream:
        json.dump(report, stream, indent=2)
    return report


def check_graph(old, new):
    normalize = lambda data: {base.canonical(k): v for k, v in data.items()}
    old_deps, new_deps = normalize(old['dependencies']), normalize(new['dependencies'])
    if len(old_deps) != len(old['dependencies']) or len(new_deps) != len(new['dependencies']):
        raise ValueError('component alias collision')
    if set(old_deps) != set(new_deps):
        raise ValueError('resolved inventory changed: ' + repr(set(old_deps) ^ set(new_deps)))
    if {base.canonical(n) for n in old['direct_dependencies']} != {base.canonical(n) for n in new['direct_dependencies']}:
        raise ValueError('direct graph changed')
    if old['target'] != new['target']:
        raise ValueError('target changed')
    for name, data in old_deps.items():
        if name == VIDEO:
            expected = {'dependencies': [{'name': 'tda-2030/claw_video', 'require': 'public'}]}
            if base.edges(new_deps[name]) != base.edges(expected):
                raise ValueError('esp_video stub graph drift')
        elif base.edges(data) != base.edges(new_deps[name]):
            raise ValueError('dependency edges changed: ' + name)
    return new_deps


def verify(source):
    source = Path(source)
    report = json.loads((source.parent / 'LOCAL.DEPENDENCIES.json').read_text())
    old = yaml.safe_load((NATIVE / 'source/dependencies.lock').read_text())
    new = yaml.safe_load((source / 'dependencies.lock').read_text())
    if digest(NATIVE / 'source/dependencies.lock') != report['old_lock_sha256']:
        raise ValueError('old lock drift')
    new_deps = check_graph(old, new)
    for name, data in report['components'].items():
        path = source / data['relative']
        if base.inventory(path) != data['files']:
            raise ValueError('local source changed: ' + name)
        resolved = new_deps[base.canonical(name)]['source']
        if resolved.get('type') != 'local' or (source / resolved['path']).resolve() != path.resolve():
            raise ValueError('solver did not use frozen local component: ' + name)
    return dict(status='official_solver_local_sources_graph_verified_with_explicit_exceptions',
                components=len(new_deps), local_overrides=report['component_count'],
                new_lock_sha256=digest(source / 'dependencies.lock'),
                exceptions=report['exceptions'], deployment_ready=False)
