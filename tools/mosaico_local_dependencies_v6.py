"""Frozen sources with an explicit historical esp_video substitution.

No global overrides, network, manual lock edits, or device operations. Preserve
each declaration's version, conditions and visibility. Historical locks are
checked separately from the effective CMake graph; neither is assumed current.
"""
import copy
import json
import os
from pathlib import Path

import yaml

from tools import mosaico_local_dependencies as base
from tools import mosaico_local_dependencies_v2 as reviewed
from tools.mosaico_legacy_build import BUILDS, NATIVE, digest

VENDOR = Path('vendor/loom_frozen_components')
GRAPH_FIELDS = ('reqs', 'priv_reqs', 'managed_reqs', 'managed_priv_reqs')


def component_path(name):
    if name == reviewed.VIDEO:
        return Path(reviewed.VIDEO_PATH)
    return VENDOR / name.replace('/', '__')


def redirect_manifest(data, directory, targets):
    """Change known source selectors, never add an edge or change flags.

    A git version is a revision selector, NOT a semantic version constraint.
    Its provenance is retained in the original manifest/lock/inventory report.
    The frozen local source is selected with '*'; conditional git versions are
    rejected until separately reviewed, never silently stripped.
    """
    result = copy.deepcopy(data)
    if not isinstance(result, dict) or result.get('overrides'):
        raise ValueError('unsupported manifest or global overrides')
    dependencies = result.get('dependencies', {})
    if not isinstance(dependencies, dict):
        raise ValueError('dependencies must be a mapping')
    for name, value in dependencies.items():
        canonical = base.canonical(name)
        # The versionless historical wrapper is an explicit replacement, not
        # a claimed registry esp_video version. Keep incoming constraints intact.
        if canonical == reviewed.VIDEO or canonical not in targets:
            continue
        if isinstance(value, str):
            value = {'version': value}
        elif isinstance(value, dict):
            value = dict(value)
        else:
            raise ValueError('unsupported dependency declaration: ' + name)
        if value.get('git'):
            if any(rule.get('version') for field in ('rules', 'matches') for rule in value.get(field, [])):
                raise ValueError('conditional git revision requires separate review')
            value['version'] = '*'
        # LocalSource gives override_path precedence. Remove only source
        # selectors (git path is a subdirectory selector, not a local source).
        for key in ('path', 'git', 'registry_url', 'service_url', 'override_path'):
            value.pop(key, None)
        value['override_path'] = os.path.relpath(targets[canonical], directory)
        dependencies[name] = value
    return result


def video_override(data, directory, target):
    """Do not invent a version or impose one visibility on all dependents."""
    result = copy.deepcopy(data)
    if not isinstance(result, dict) or result.get('overrides'):
        raise ValueError('existing overrides require separate review')
    result['overrides'] = [{reviewed.VIDEO: {
        'with': {reviewed.VIDEO: {'path': os.path.relpath(target, directory)}},
        'reason': 'Retain the exact historical project-local esp_video wrapper to claw_video; not registry esp_video'
    }}]
    return result


def semantic_manifest(data):
    """Source-free, representation-normalized original manifest contract."""
    result = copy.deepcopy(data)
    for name, value in result.get('dependencies', {}).items():
        if isinstance(value, str):
            value = {'version': value}
        value = dict(value)
        if value.get('git'):
            value['version'] = '*'
        for key in ('path', 'git', 'registry_url', 'service_url', 'override_path'):
            value.pop(key, None)
        result['dependencies'][name] = value
    return result


def normalized_edges(data):
    result = []
    for item in data.get('dependencies', []):
        item = dict(item)
        for key in ('version', 'path', 'git', 'registry_url', 'override_path'):
            item.pop(key, None)
        item['name'] = base.canonical(item['name'])
        public = item.pop('public', None)
        require = item.get('require', 'private')
        if public is not None:
            if 'require' in item:
                raise ValueError('ambiguous public/require')
            require = 'public' if public else 'private'
        item['require'] = 'no' if require is False else require
        for key in ('matches', 'rules'):
            if not item.get(key):
                item.pop(key, None)
        result.append(json.dumps(item, sort_keys=True))
    return sorted(result)


def graph_differences(old, new):
    """Report all differences. Only visibility spelling/default is normalized."""
    def normalize(deps):
        result = {base.canonical(n): v for n, v in deps.items()}
        if len(result) != len(deps):
            raise ValueError('component alias collision')
        return result
    before, after = normalize(old['dependencies']), normalize(new['dependencies'])
    differences = {}
    if old['target'] != new['target']:
        differences['target'] = [old['target'], new['target']]
    for field, a, b in (
        ('inventory', set(before), set(after)),
        ('direct', {base.canonical(n) for n in old['direct_dependencies']},
         {base.canonical(n) for n in new['direct_dependencies']}),
    ):
        if a != b:
            differences[field] = dict(missing=sorted(a - b), added=sorted(b - a))
    edges = {}
    for name in sorted(set(before) & set(after)):
        expected = before[name]
        if name == reviewed.VIDEO:
            expected = {'dependencies': [{'name': 'tda-2030/claw_video', 'public': True}]}
        a, b = normalized_edges(expected), normalized_edges(after[name])
        if a != b:
            edges[name] = dict(before=a, after=b)
    if edges:
        differences['edges'] = edges
    return differences


def cmake_graph_differences(old, new):
    before, after = old['build_component_info'], new['build_component_info']
    result = {}
    if set(before) != set(after):
        result['inventory'] = dict(missing=sorted(set(before) - set(after)),
                                   added=sorted(set(after) - set(before)))
    for name in sorted(set(before) & set(after)):
        changes = {field: dict(before=sorted(before[name].get(field, [])),
                               after=sorted(after[name].get(field, [])))
                   for field in GRAPH_FIELDS
                   if set(before[name].get(field, [])) != set(after[name].get(field, []))}
        if changes:
            result[name] = changes
    return result


def prepare(source):
    source = Path(source)
    if source.parent.parent != BUILDS or source.name != 'source' or source.is_symlink():
        raise ValueError('expected isolated legacy source')
    report_path = source.parent / 'LOCAL.DEPENDENCIES.json'
    if report_path.exists() or report_path.is_symlink() or (source / VENDOR).exists():
        raise ValueError('fresh dependency staging required')
    native = NATIVE / 'source'
    old_lock = native / 'dependencies.lock'
    if (source / 'dependencies.lock').read_bytes() != old_lock.read_bytes():
        raise ValueError('lock changed before official solver')
    lock = yaml.safe_load(old_lock.read_text())
    components = base.external_components(lock)
    from idf_component_tools.hash_tools.validate import (
        validate_hash_eq_hashfile, validate_hashfile_eq_hashdir, validate_hash_eq_hashdir)
    records = {}
    # Fully validate every original and copy before relocating any directory.
    for name, data in sorted(components.items()):
        original = native / reviewed.component_path(name)
        files = base.inventory(original)
        if base.inventory(source / reviewed.component_path(name)) != files:
            raise ValueError('dependency copy differs: ' + name)
        integrity = 'official_hash_and_checksums_verified'
        if name == reviewed.VIDEO:
            reviewed.video_stub(original)
            integrity = 'existing_local_stub_not_registry_esp_video'
        else:
            validate_hash_eq_hashfile(original, data['component_hash'])
            if name == reviewed.CAM:
                validate_hash_eq_hashdir(reviewed.CACHE_SENSOR, data['component_hash'])
                validate_hashfile_eq_hashdir(reviewed.CACHE_SENSOR)
                reviewed.sensor_difference(base.inventory(reviewed.CACHE_SENSOR), files)
                integrity = 'exact_preexisting_sensor_patch_retained'
            else:
                validate_hashfile_eq_hashdir(original)
        records[name] = dict(relative=component_path(name).as_posix(), files_before=files,
                             locked_version=data['version'], component_hash=data['component_hash'],
                             origin=data['source'], integrity=integrity)
    # Rename only this new copy, preserving even unused historical inputs. The
    # manager may create/clean managed_components but cannot own our vendor tree.
    (source / VENDOR).parent.mkdir(exist_ok=True)
    (source / 'managed_components').rename(source / VENDOR)
    targets = {base.canonical(n): source / component_path(n) for n in components}
    # Git manifests can refer to sibling components that were historically
    # shadowed by project-local roots (e.g. mosaico_boot_splash). Relocation
    # must select that verified old effective root, not a now-missing sibling.
    for name, data in lock['dependencies'].items():
        if data.get('source', {}).get('type') == 'local':
            relative = Path(data['source']['path'])
            if relative.is_absolute():
                relative = relative.relative_to(native)
            if '..' in relative.parts:
                raise ValueError('local lock source escapes isolated tree')
            if relative.parts[0] == 'managed_components':
                relative = VENDOR / Path(*relative.parts[1:])
            target = source / relative
            canonical = base.canonical(name)
            if canonical in targets and targets[canonical] != target:
                raise ValueError('ambiguous effective component root: ' + name)
            targets[canonical] = target
    old_description = native / 'build/project_description.json'
    description = json.loads(old_description.read_text())
    roots = {source / component_path(n) for n in components}
    for data in description['build_component_info'].values():
        original = Path(data['dir'])
        if original.is_relative_to(native):
            relative = original.relative_to(native)
            if relative.parts[0] == 'managed_components':
                relative = VENDOR / Path(*relative.parts[1:])
            roots.add(source / relative)
    # Include all old lock local roots, even conditionally inactive components.
    for data in lock['dependencies'].values():
        if data.get('source', {}).get('type') == 'local':
            relative = Path(data['source']['path'])
            if relative.is_absolute():
                relative = relative.relative_to(native)
            roots.add(source / relative)
    changes = {}
    for directory in sorted(roots):
        path = directory / 'idf_component.yml'
        if not path.exists():
            continue
        if not directory.resolve().is_relative_to(source.resolve()) or path.is_symlink():
            raise ValueError('manifest escapes isolated source')
        before = yaml.safe_load(path.read_text())
        after = redirect_manifest(before, directory, targets)
        if semantic_manifest(before) != semantic_manifest(after):
            raise ValueError('manifest semantics changed')
        if before != after:
            old_hash = digest(path)
            path.write_text(yaml.safe_dump(after, sort_keys=False))
            changes[path.relative_to(source).as_posix()] = dict(before=old_hash, after=digest(path),
                semantic_contract=semantic_manifest(before))
    # Apply exactly one official top-level substitution, with no visibility or
    # version attributes. All incoming video constraints/conditions remain in
    # their original manifests; CMake injects each edge's original visibility.
    main = source / 'main/idf_component.yml'
    before_override = yaml.safe_load(main.read_text())
    after_override = video_override(before_override, main.parent, source / component_path(reviewed.VIDEO))
    old_hash = changes.get('main/idf_component.yml', {}).get('before', digest(main))
    main.write_text(yaml.safe_dump(after_override, sort_keys=False))
    changes['main/idf_component.yml'] = dict(before=old_hash, after=digest(main),
        semantic_contract=semantic_manifest(after_override),
        explicit_video_replacement=True)
    for name, record in records.items():
        record['files_after'] = base.inventory(source / record['relative'])
        changed = {n for n in record['files_before'] if record['files_before'][n] != record['files_after'].get(n)}
        if changed - {'idf_component.yml'} or set(record['files_before']) != set(record['files_after']):
            raise ValueError('non-manifest vendor file changed: ' + name)
    # Exercise the installed official parser BEFORE CMake, not just YAML shape.
    from idf_component_tools.manager import ManifestManager
    parsed = 0
    for directory in sorted(roots):
        if (directory / 'idf_component.yml').is_file():
            ManifestManager(directory, directory.name).load()
            parsed += 1
    report = dict(schema=6, components=records, component_count=len(records), manifests=changes,
        effective_local_root_redirection=True,
        official_manifest_parse_count=parsed, git_revision_selector='frozen_original_provenance_local_version_star',
        old_lock_sha256=digest(old_lock), old_description_sha256=digest(old_description),
        manager_enabled=True, global_overrides=[reviewed.VIDEO], lock_manually_edited=False,
        video_replacement='historical_versionless_wrapper_not_registry_2.4.1',
        source_mechanism='per-edge frozen sources plus one explicit historical video replacement',
        deployment_ready=False)
    with report_path.open('x') as stream:
        json.dump(report, stream, indent=2)
    return report


def verify(source):
    source = Path(source)
    report = json.loads((source.parent / 'LOCAL.DEPENDENCIES.json').read_text())
    native = NATIVE / 'source'
    if digest(native / 'dependencies.lock') != report['old_lock_sha256']:
        raise ValueError('old lock drift')
    if digest(native / 'build/project_description.json') != report['old_description_sha256']:
        raise ValueError('old effective graph drift')
    for name, record in report['components'].items():
        if base.inventory(source / record['relative']) != record['files_after']:
            raise ValueError('frozen component drift: ' + name)
        if base.inventory(native / reviewed.component_path(name)) != record['files_before']:
            raise ValueError('original component drift: ' + name)
    for relative, record in report['manifests'].items():
        path = source / relative
        if digest(path) != record['after'] or semantic_manifest(yaml.safe_load(path.read_text())) != record['semantic_contract']:
            raise ValueError('redirected manifest drift: ' + relative)
    old = yaml.safe_load((native / 'dependencies.lock').read_text())
    new = yaml.safe_load((source / 'dependencies.lock').read_text())
    lock_diff = graph_differences(old, new)
    cmake_diff = cmake_graph_differences(
        json.loads((native / 'build/project_description.json').read_text()),
        json.loads((source / 'build/project_description.json').read_text()))
    resolved = {base.canonical(n): d for n, d in new['dependencies'].items()}
    wrong_sources = []
    for name, record in report['components'].items():
        data = resolved.get(base.canonical(name), {}).get('source', {})
        if data.get('type') != 'local' or (source / data.get('path', '')).resolve() != (source / record['relative']).resolve():
            wrong_sources.append(name)
    audit = dict(lock_differences=lock_diff, cmake_differences=cmake_diff,
                 wrong_sources=wrong_sources, deployment_ready=False)
    with (source.parent / 'DEPENDENCIES.GRAPH.AUDIT.json').open('x') as stream:
        json.dump(audit, stream, indent=2)
    if lock_diff or cmake_diff or wrong_sources:
        raise ValueError('dependency graph/source differences remain; see immutable graph audit; no ninja')
    return dict(status='explicit_video_replacement_and_both_graphs_verified',
                components=len(resolved), local_components=len(report['components']),
                new_lock_sha256=digest(source / 'dependencies.lock'), deployment_ready=False)

