"""Source-aware isolated preparation, without solving, configuring or building.

Keep v6 and every historical lock/source unchanged. The official component
manager must later generate a new lock; this module cannot accept a graph.
"""
import copy
import json
from pathlib import Path

import yaml
from idf_component_tools.manager import ManifestManager
from idf_component_tools.manifest import ComponentRequirement

from tools import mosaico_dependency_contract as contract
from tools import mosaico_local_dependencies_v6 as previous
from tools import mosaico_legacy_build as legacy

base, reviewed = previous.base, previous.reviewed
NATIVE, BUILDS, VENDOR = previous.NATIVE, previous.BUILDS, previous.VENDOR
ALIASES = ('espressif/i2c_bus', 'espressif/touch_sensor_lowlevel')


def verify_local_copy(native, source, relative):
    before = base.inventory(native / relative)
    after = base.inventory(source / relative)
    if set(before) != set(after):
        raise ValueError('local root inventory differs: ' + str(relative))
    for name in before:
        if before[name] == after[name]:
            continue
        full = (Path(relative) / name).as_posix()
        if full not in legacy.PATCH_NAMES or full == 'main/app_recovery.c':
            raise ValueError('unreviewed local root change: ' + full)
        expected = legacy.transform(full, (native / full).read_text())
        if (source / full).read_text() != expected:
            raise ValueError('legacy local patch differs: ' + full)
    return before


def relocated(relative):
    relative = Path(relative)
    if relative.is_absolute() or '..' in relative.parts:
        raise ValueError('component path escapes isolated tree')
    if relative.parts and relative.parts[0] == 'managed_components':
        return VENDOR / Path(*relative.parts[1:])
    return relative


def candidate_manifest(original, metadata, directory, targets, qualified):
    """API binding precedes name qualification and source selection.

    Only reviewed identities may change names. v6 retains constraints, flags,
    conditions and the separately reviewed git-revision-to-local-star rule.
    """
    bound = contract.bind_api_manifest(original, metadata) if metadata else copy.deepcopy(original)
    qualified_data = contract.qualify_frozen_names(bound, qualified)
    after = previous.redirect_manifest(qualified_data, directory, targets)
    if previous.semantic_manifest(qualified_data) != previous.semantic_manifest(after):
        raise ValueError('source redirection changed dependency semantics')
    return after


def visibility_changes(before, after):
    def edges(data):
        result = {}
        for name, value in data.get('dependencies', {}).items():
            req = ComponentRequirement(name=name, **({'version': value} if isinstance(value, str) else value))
            key = contract.canonical(name)
            if key in result:
                raise ValueError('duplicate edge identity')
            result[key] = req
        return result
    a, b = edges(before), edges(after)
    if set(a) != set(b):
        raise ValueError('dependency inventory changed')
    changes = []
    for name in a:
        left = 'public' if a[name].is_public else 'private' if a[name].is_required else 'no'
        right = 'public' if b[name].is_public else 'private' if b[name].is_required else 'no'
        if left != right:
            changes.append(dict(name=name, before=left, after=right))
    return changes


def prepare(source, metadata_index, expected_index_sha256):
    source = Path(source)
    if source.parent.parent != BUILDS or source.name != 'source' or source.is_symlink():
        raise ValueError('expected isolated legacy source')
    for parent in source.parents:
        if parent.is_symlink():
            raise ValueError('symlink source parent')
    report_path = source.parent / 'LOCAL.DEPENDENCIES.json'
    if report_path.exists() or report_path.is_symlink() or (source / VENDOR).exists() or (source / VENDOR).is_symlink():
        raise ValueError('fresh dependency staging required')
    native = NATIVE / 'source'
    old_lock = native / 'dependencies.lock'
    if (source / 'dependencies.lock').read_bytes() != old_lock.read_bytes():
        raise ValueError('lock changed before official solver')
    lock = yaml.safe_load(old_lock.read_text())
    metadata = contract.load_metadata(metadata_index, expected_index_sha256, lock)
    components = base.external_components(lock)
    from idf_component_tools.hash_tools.validate import (
        validate_hash_eq_hashfile, validate_hashfile_eq_hashdir, validate_hash_eq_hashdir)
    records = {}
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
        records[name] = dict(relative=previous.component_path(name).as_posix(), files_before=files,
                             locked_version=data['version'], component_hash=data['component_hash'],
                             origin=data['source'], integrity=integrity)
    qualified = {name: contract.verified_target(name, native / reviewed.component_path(name), native,
        records[name]['files_before'], lock['dependencies'][name]) for name in ALIASES}
    targets = {contract.canonical(n): source / previous.component_path(n) for n in components}
    old_description = native / 'build/project_description.json'
    roots = {Path(reviewed.component_path(n)) for n in components}
    for data in json.loads(old_description.read_text())['build_component_info'].values():
        original = Path(data['dir'])
        if original.is_relative_to(native):
            roots.add(original.relative_to(native))
    locals_before = {}
    for name, data in lock['dependencies'].items():
        if data.get('source', {}).get('type') != 'local':
            continue
        relative = Path(data['source']['path'])
        if relative.is_absolute():
            relative = relative.relative_to(native)
        target = source / relocated(relative)
        identity = contract.canonical(name)
        if identity in targets and targets[identity] != target:
            raise ValueError('ambiguous effective local root: ' + name)
        # A local root must be a complete, unchanged copy, not just a pathname.
        locals_before[name] = dict(relative=relocated(relative).as_posix(),
            original_relative=relative.as_posix(), files_before=verify_local_copy(native, source, relative))
        targets[identity] = target
        roots.add(relative)
    api_paths = {Path(reviewed.component_path(n)): n for n in metadata}
    plans = {};seen_api=set();renames=[];visibility=[]
    for relative in sorted(roots):
        path = source / relative / 'idf_component.yml'
        if not path.exists():
            continue
        if path.is_symlink() or not path.resolve().is_relative_to(source.resolve()):
            raise ValueError('manifest escapes isolated source')
        original_path = native / relative / 'idf_component.yml'
        expected = original_path.read_bytes()
        # The legacy staging layer already relocates this generated text.
        if relative == Path('components/gen_bmgr_codes'):
            expected = expected.replace(str(native).encode(), str(source).encode())
        if path.read_bytes() != expected:
            raise ValueError('original declaration drift: ' + str(relative))
        before = yaml.safe_load(path.read_text())
        name = api_paths.get(relative)
        bound = metadata.get(name)
        directory = source / relocated(relative)
        after = candidate_manifest(before, bound, directory, targets, qualified)
        for dep in before.get('dependencies', {}):
            identity = contract.canonical(dep)
            if dep != identity and identity in qualified:
                renames.append(dict(manifest=relative.as_posix(), before=dep, after=identity))
        if bound:
            seen_api.add(name)
            visibility.extend(dict(component=name, **row) for row in visibility_changes(before, after))
        if relative == Path('main'):
            after = previous.video_override(after, directory, source / previous.component_path(reviewed.VIDEO))
        plans[(relocated(relative) / 'idf_component.yml').as_posix()] = dict(
            before=contract.sha(path), after_data=after, api_component=name,
            original_relative=(relative / 'idf_component.yml').as_posix())
    if seen_api != set(metadata):
        raise ValueError('metadata manifest inventory incomplete')
    # All inputs and candidate semantics are checked before the first mutation.
    (source / VENDOR).parent.mkdir(exist_ok=True)
    (source / 'managed_components').rename(source / VENDOR)
    changes = {}
    for relative, plan in plans.items():
        path = source / relative
        if contract.sha(path) != plan['before'] or path.is_symlink():
            raise ValueError('planned manifest changed before write')
        text = yaml.safe_dump(plan['after_data'], sort_keys=False)
        if yaml.safe_load(path.read_text()) != plan['after_data']:
            path.write_text(text)
        ManifestManager(path.parent, path.parent.name).load()
        changes[relative] = dict(before=plan['before'], after=contract.sha(path),
            original_relative=plan['original_relative'], api_component=plan['api_component'],
            candidate_manifest=plan['after_data'], official_parser=True)
    for name, record in records.items():
        record['files_after'] = base.inventory(source / record['relative'])
        changed = {n for n in record['files_before'] if record['files_before'][n] != record['files_after'].get(n)}
        if changed - {'idf_component.yml'} or set(record['files_before']) != set(record['files_after']):
            raise ValueError('non-manifest component file changed: ' + name)
    for record in locals_before.values():
        record['files_after'] = base.inventory(source / record['relative'])
    if (source / 'dependencies.lock').read_bytes() != old_lock.read_bytes():
        raise ValueError('lock changed during preparation')
    report = dict(schema=7, stage='source_aware_prepared_not_solved', components=records, component_count=len(records),
        local_components=locals_before,
        manifests=changes, official_manifest_parse_count=len(changes),
        api_components=sorted(metadata), metadata_index=str(Path(metadata_index).resolve()),
        metadata_index_sha256=expected_index_sha256, metadata_body_sha256={n:d['body_sha256'] for n,d in metadata.items()},
        alias_identities=list(ALIASES), name_qualifications=renames, visibility_changes=visibility,
        old_lock_sha256=contract.sha(old_lock), old_description_sha256=contract.sha(old_description),
        manager_enabled=True, lock_manually_edited=False, global_overrides=[reviewed.VIDEO],
        strict_graph_accepted=False, deployment_ready=False)
    with report_path.open('x') as f:
        json.dump(report, f, indent=2)
    return report


def verify_prepared(source, expected_report_sha256):
    """Verify a frozen preparation receipt, not a solved lock or CMake graph."""
    source = Path(source)
    path = source.parent / 'LOCAL.DEPENDENCIES.json'
    if path.is_symlink() or contract.sha(path) != expected_report_sha256:
        raise ValueError('preparation receipt drift')
    report = json.loads(path.read_text())
    if report['schema'] != 7 or report['strict_graph_accepted'] or report['deployment_ready']:
        raise ValueError('unexpected preparation receipt')
    native = NATIVE / 'source'
    for path, expected in ((native / 'dependencies.lock', report['old_lock_sha256']),
                           (source / 'dependencies.lock', report['old_lock_sha256']),
                           (native / 'build/project_description.json', report['old_description_sha256'])):
        if contract.sha(path) != expected:
            raise ValueError('frozen lock/description drift')
    contract.load_metadata(report['metadata_index'], report['metadata_index_sha256'],
                           yaml.safe_load((native / 'dependencies.lock').read_text()))
    for name, record in report['components'].items():
        if base.inventory(native / reviewed.component_path(name)) != record['files_before']:
            raise ValueError('original component drift: ' + name)
        if base.inventory(source / record['relative']) != record['files_after']:
            raise ValueError('prepared component drift: ' + name)
    for name, record in report['local_components'].items():
        if (base.inventory(native / record['original_relative']) != record['files_before']
                or base.inventory(source / record['relative']) != record['files_after']):
            raise ValueError('local component drift: ' + name)
    for relative, record in report['manifests'].items():
        path = source / relative
        if path.is_symlink() or contract.sha(path) != record['after'] or yaml.safe_load(path.read_text()) != record['candidate_manifest']:
            raise ValueError('prepared manifest drift: ' + relative)
        ManifestManager(path.parent, path.parent.name).load()
    return dict(status='frozen_preparation_verified_not_solved', components=report['component_count'],
        manifests=len(report['manifests']), api_components=len(report['api_components']),
        name_qualifications=len(report['name_qualifications']), visibility_changes=len(report['visibility_changes']),
        strict_graph_accepted=False, deployment_ready=False)
