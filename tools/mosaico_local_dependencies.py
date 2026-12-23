"""Use official manifest overrides for verified, already downloaded dependencies.

No lockfile edits, SDK/cache edits, downloads or device operations. The official
solver remains enabled and must regenerate and validate the local lock graph.
"""
import hashlib
import json
from pathlib import Path

import yaml

from tools.mosaico_legacy_build import NATIVE, BUILDS, digest


def inventory(directory):
    directory = Path(directory)
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError('dependency directory unavailable or symlink')
    result = {}
    for path in sorted(directory.rglob('*')):
        if any(p in ('.git', '__pycache__', '.DS_Store') for p in path.relative_to(directory).parts):
            continue
        if path.is_symlink():
            raise ValueError('symlink dependency input')
        if path.is_file():
            result[path.relative_to(directory).as_posix()] = digest(path)
    if 'CMakeLists.txt' not in result:
        raise ValueError('dependency has no CMakeLists.txt')
    return result


def external_components(lock):
    result = {}
    for name, data in lock['dependencies'].items():
        if data.get('source', {}).get('type') in ('git', 'service'):
            if not data.get('component_hash') or not data.get('version'):
                raise ValueError('unlocked dependency')
            result[name] = data
    if not result:
        raise ValueError('empty dependency inventory')
    return result


def write_overrides(text, components):
    data = yaml.safe_load(text)
    if data.get('overrides'):
        raise ValueError('existing overrides must be reviewed')
    entries = []
    for name in sorted(components):
        if not name or any(p in ('.', '..') for p in name.split('/')):
            raise ValueError('invalid component name')
        entries.append({name: {'with': {name: {'path': '../managed_components/' + name.replace('/', '__')}},
                               'reason': 'offline copy verified against native-control locked source'}})
    return text.rstrip() + '\n\n' + yaml.safe_dump({'overrides': entries}, sort_keys=False)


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
        raise ValueError('original lock not byte identical before solving')
    lock = yaml.safe_load(old_lock.read_text())
    components = external_components(lock)
    records = {}
    from idf_component_tools.hash_tools.validate import validate_hash_eq_hashfile, validate_hashfile_eq_hashdir
    for name, data in sorted(components.items()):
        relative = 'managed_components/' + name.replace('/', '__')
        original, target = native / relative, source / relative
        validate_hash_eq_hashfile(original, data['component_hash'])
        validate_hashfile_eq_hashdir(original)
        files = inventory(original)
        if inventory(target) != files:
            raise ValueError('dependency copy differs: ' + name)
        records[name] = {'origin': data['source'], 'locked_version': data['version'],
                         'component_hash': data['component_hash'], 'files': files}
    # Change only the isolated main manifest. The official solver owns the lock.
    path = source / 'main/idf_component.yml'
    if path.is_symlink() or path.read_bytes() != (native / 'main/idf_component.yml').read_bytes():
        raise ValueError('main manifest drift')
    before = digest(path)
    path.write_text(write_overrides(path.read_text(), components))
    report = {'schema': 1, 'old_lock_sha256': digest(old_lock), 'main_manifest_before': before,
              'main_manifest_after': digest(path), 'components': records, 'component_count': len(records),
              'manager_enabled': True, 'lock_manually_edited': False, 'deployment_ready': False}
    with report_path.open('x') as stream:
        json.dump(report, stream, indent=2)
    return report


def canonical(name):
    return name if '/' in name else 'espressif/' + name


def edges(data):
    # Source selectors change from registry/git to frozen local paths, not edges,
    # visibility or conditional rules. Component content supplies pinned identity.
    ignored = {'version', 'path', 'git', 'registry_url', 'override_path'}
    return sorted(json.dumps({k: canonical(v) if k == 'name' else v for k, v in dep.items()
                              if k not in ignored}, sort_keys=True)
                  for dep in data.get('dependencies', []))


def verify(source):
    source = Path(source)
    report = json.loads((source.parent / 'LOCAL.DEPENDENCIES.json').read_text())
    old = yaml.safe_load((NATIVE / 'source/dependencies.lock').read_text())
    new = yaml.safe_load((source / 'dependencies.lock').read_text())
    assert digest(NATIVE / 'source/dependencies.lock') == report['old_lock_sha256']
    normalize = lambda data: {canonical(k): v for k, v in data.items()}
    old_deps, new_deps = normalize(old['dependencies']), normalize(new['dependencies'])
    if len(old_deps) != len(old['dependencies']) or len(new_deps) != len(new['dependencies']):
        raise ValueError('component alias collision')
    if set(old_deps) != set(new_deps):
        raise ValueError('resolved dependency inventory changed')
    if {canonical(n) for n in old['direct_dependencies']} != {canonical(n) for n in new['direct_dependencies']}:
        raise ValueError('direct dependency graph changed')
    if old['target'] != new['target']:
        raise ValueError('target changed')
    for name, data in old_deps.items():
        if edges(data) != edges(new_deps[name]):
            raise ValueError('dependency edges changed: ' + name)
    for name, data in report['components'].items():
        path = source / 'managed_components' / name.replace('/', '__')
        if inventory(path) != data['files']:
            raise ValueError('local source changed: ' + name)
        local = new_deps[canonical(name)]['source']
        if local.get('type', 'local') != 'local' or (source / local['path']).resolve() != path.resolve():
            raise ValueError('solver did not use frozen local component: ' + name)
    return {'status': 'official_local_solver_graph_and_sources_verified',
            'components': len(new_deps), 'local_overrides': report['component_count'],
            'new_lock_sha256': digest(source / 'dependencies.lock'), 'deployment_ready': False}
