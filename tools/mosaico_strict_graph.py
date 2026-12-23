"""Hash-bound, source-aware lock AND effective CMake graph gate.

freeze_prepared() consumes a verified v7 preparation, never a solved graph.
Only verify_solution() reads the two new official outputs. Neither function
configures, downloads, edits a lock, builds, or authorizes deployment.
"""
import copy
import json
import re
from pathlib import Path

import yaml

from tools import mosaico_local_dependencies_v7 as preparation

sha = preparation.contract.sha
inventory = preparation.base.inventory
GRAPH_FIELDS = ('reqs', 'priv_reqs', 'managed_reqs', 'managed_priv_reqs')
NODE_FIELDS = {'source', 'version', 'component_hash', 'targets', 'dependencies'}
EDGE_FIELDS = {'name', 'version', 'public', 'require', 'rules', 'matches',
               'git', 'path', 'override_path', 'registry_url', 'service_url'}
LOCK_FIELDS = {'dependencies', 'direct_dependencies', 'target', 'version', 'manifest_hash'}


def checked_path(path, root):
    """Reject symlinks at every level, including vendor parent directories."""
    path, root = Path(path), Path(root)
    if not path.is_absolute():
        path = root / path
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError('source path escapes reviewed root')
    for item in (path, *path.parents):
        if item.is_symlink():
            raise ValueError('symlink source path or parent')
    if not path.exists():
        raise ValueError('source path missing')
    return path.resolve()


def identity(name, references, aliases):
    if not isinstance(name, str) or not name or name == 'espressif/idf':
        raise ValueError('invalid or namespaced special idf identity')
    if name == 'idf' or name in references:
        return name
    qualified = 'espressif/' + name
    if '/' not in name and qualified in aliases and qualified in references:
        return qualified
    raise ValueError('unreviewed node identity: ' + name)


def edge_identity(name, references, aliases):
    if name == 'espressif/idf' or not isinstance(name, str) or not name:
        raise ValueError('invalid edge identity')
    if name == 'idf' or name in references:
        return name
    qualified = 'espressif/' + name
    if '/' not in name and qualified in references:
        # This is a declaration spelling, not permission to merge lock nodes.
        return qualified
    return name


def visibility(edge):
    if 'public' in edge and 'require' in edge:
        raise ValueError('ambiguous edge visibility')
    if 'public' in edge:
        if type(edge['public']) is not bool:
            raise ValueError('public must be boolean')
        return 'public' if edge['public'] else 'private'
    value = edge.get('require', 'private')
    if value is False:
        return 'no'
    if value not in ('private', 'public', 'no') or value is True:
        raise ValueError('unknown edge visibility')
    return value


def edges(raw, owner, references, aliases, root, original=False):
    """Remove selectors only AFTER resolving them to exact proven sources."""
    result = {}
    if not isinstance(raw, list):
        raise ValueError('dependencies must be a list')
    for edge in raw:
        if not isinstance(edge, dict) or set(edge) - EDGE_FIELDS:
            raise ValueError('unknown dependency fields')
        name = edge_identity(edge['name'], references, aliases)
        if name in result:
            raise ValueError('duplicate dependency identity; never merge edges')
        target = references.get(name)
        version = edge.get('version', '*')
        if not isinstance(version, str):
            raise ValueError('dependency version must be a string')
        if edge.get('git'):
            if not original or target is None:
                raise ValueError('unexpected git selector')
            provenance = target['provenance']
            source = provenance['source']
            if (source.get('type') != 'git' or edge['git'] != source.get('git')
                    or edge.get('path', '.') != source.get('path', '.')
                    or version != provenance['version'] or edge.get('override_path')):
                raise ValueError('git source/revision differs')
            if any(rule.get('version') for field in ('rules', 'matches') for rule in edge.get(field, [])):
                raise ValueError('conditional git revision requires review')
            version = '*'
        else:
            selectors = [k for k in ('path', 'override_path') if k in edge]
            if len(selectors) > 1:
                raise ValueError('ambiguous local selector')
            if selectors:
                if target is None:
                    raise ValueError('local selector has no frozen target')
                which = 'before' if original else 'after'
                destination = checked_path(Path(owner) / edge[selectors[0]], root)
                expected = checked_path(target[which], root)
                if destination != expected or not destination.samefile(expected):
                    raise ValueError('dependency selector targets different source')
        for key in ('registry_url', 'service_url'):
            if key in edge:
                if edge[key] not in ('https://components.espressif.com', 'https://components.espressif.com/'):
                    raise ValueError('unreviewed dependency registry')
                if not original and ('path' in edge or 'override_path' in edge):
                    raise ValueError('mixed registry/local source selector')
        shape = dict(name=name, version=version, require=visibility(edge))
        for field in ('rules', 'matches'):
            value = edge.get(field, [])
            if not isinstance(value, list):
                raise ValueError('conditions must be lists')
            shape[field] = copy.deepcopy(value)
        result[name] = shape
    return result


def manifest_edges(data):
    result = []
    for name, value in data.get('dependencies', {}).items():
        item = {'version': value} if isinstance(value, str) else dict(value)
        result.append(dict(item, name=name))
    return result


def verify_frozen_inputs(contract):
    if contract.get('schema') != 1 or contract.get('stage') != 'prepared_graph_contract_not_solved':
        raise ValueError('unexpected strict graph contract')
    for name, digest in contract['pins'].items():
        path = Path(name)
        checked_path(path, contract['workspace'])
        if sha(path) != digest:
            raise ValueError('frozen graph input drift: ' + name)
    for reference in contract['references'].values():
        for side in ('before', 'after'):
            root = contract['old_root'] if side == 'before' else contract['new_root']
            path = checked_path(reference[side], root)
            if inventory(path) != reference['files_' + side]:
                raise ValueError('source content drift: ' + str(path))


def freeze_prepared(source, receipt_sha256):
    """Produce a review contract; this does NOT accept an actual solution."""
    source = Path(source).resolve()
    preparation.verify_prepared(source, receipt_sha256)
    receipt_path = source.parent / 'LOCAL.DEPENDENCIES.json'
    receipt = json.loads(receipt_path.read_text())
    old_root = preparation.NATIVE / 'source'
    old_path = old_root / 'dependencies.lock'
    old = yaml.safe_load(old_path.read_text())
    references = {}
    for name, record in receipt['components'].items():
        node = old['dependencies'][name]
        if (record['origin'] != node['source'] or record['locked_version'] != node['version']
                or record['component_hash'] != node['component_hash']):
            raise ValueError('original source/version/hash provenance differs')
        references[name] = dict(before=str(old_root / preparation.reviewed.component_path(name)),
            after=str(source / record['relative']), files_before=record['files_before'],
            files_after=record['files_after'], provenance=copy.deepcopy(node))
    for name, record in receipt['local_components'].items():
        if name in references:
            raise ValueError('local/external node collision')
        references[name] = dict(before=str(old_root / record['original_relative']),
            after=str(source / record['relative']), files_before=record['files_before'],
            files_after=record['files_after'], provenance=copy.deepcopy(old['dependencies'][name]))
    if set(old['dependencies']) != set(references) | {'idf'}:
        raise ValueError('incomplete frozen node inventory')
    aliases = receipt['alias_identities']
    expected = {}
    for name, ref in references.items():
        before = old['dependencies'][name]
        if set(before) - NODE_FIELDS:
            raise ValueError('unknown original node fields')
        manifest = Path(ref['after']) / 'idf_component.yml'
        data = yaml.safe_load(manifest.read_text()) if manifest.exists() else {}
        version = str(data.get('version', '*'))
        # A local wrapper is NOT registry esp_video 2.4.1. Git provenance stays
        # in the hash-bound original lock, never masquerading as local semver.
        wrapper = name == preparation.reviewed.VIDEO
        if before['source']['type'] != 'git' and not wrapper and version != before.get('version', '*'):
            raise ValueError('local candidate version differs from original lock: ' + name)
        expected_edges = edges(manifest_edges(data), ref['after'], references, aliases, source)
        try:
            original_edges = edges(before.get('dependencies', []), ref['before'], references, aliases,
                                   old_root, original=True)
        except ValueError as error:
            raise ValueError('original locked declaration for ' + name + ': ' + str(error)) from error
        if not wrapper and original_edges != expected_edges:
            raise ValueError('prepared declarations differ from original locked semantics: ' + name)
        targets = sorted(data.get('targets', []))
        if not wrapper and targets != sorted(before.get('targets', [])):
            raise ValueError('prepared target conditions differ: ' + name)
        expected[name] = dict(version=version, targets=targets, dependencies=expected_edges)
    old_idf = old['dependencies']['idf']
    if set(old_idf) != {'source', 'version'} or old_idf['source'] != {'type': 'idf'}:
        raise ValueError('special idf source differs')
    expected['idf'] = dict(version=old_idf['version'], targets=[], dependencies={})
    pins = {str(old_path): sha(old_path), str(receipt_path): receipt_sha256}
    description = old_root / 'build/project_description.json'
    pins[str(description)] = receipt['old_description_sha256']
    metadata_index = Path(receipt['metadata_index'])
    pins[str(metadata_index)] = receipt['metadata_index_sha256']
    for name, digest in receipt['metadata_body_sha256'].items():
        pins[str(metadata_index.parent / 'followed' / (name.replace('/', '__') + '.body'))] = digest
    for relative, data in receipt['manifests'].items():
        pins[str(source / relative)] = data['after']
    frozen = dict(schema=1, stage='prepared_graph_contract_not_solved', workspace=str(preparation.BUILDS.parents[2]),
        old_root=str(old_root), new_root=str(source), aliases=aliases, references=references,
        expected_nodes=expected, direct=sorted(old['direct_dependencies']),
        target=old['target'], lock_version=old['version'], pins=pins,
        old_description=json.loads(description.read_text()),
        strict_graph_accepted=False, deployment_ready=False)
    verify_frozen_inputs(frozen)
    return frozen


def lock_differences(contract, candidate):
    """Compare source-proven nodes, exact constraints/conditions and roots."""
    if set(candidate) != LOCK_FIELDS or not re.fullmatch('[0-9a-f]{64}', candidate['manifest_hash']):
        raise ValueError('unknown or incomplete official lock schema')
    references, aliases = contract['references'], contract['aliases']
    nodes, spellings = {}, {}
    for raw_name, node in candidate['dependencies'].items():
        name = identity(raw_name, references, aliases)
        if (not isinstance(node, dict) or set(node) - NODE_FIELDS
                or not isinstance(node.get('source'), dict)):
            raise ValueError('unknown candidate node fields')
        if name == 'idf':
            if node.get('source') != {'type': 'idf'} or 'component_hash' in node:
                raise ValueError('special idf source differs')
            owner = contract['new_root']
        else:
            if set(node['source']) != {'type', 'path'} or node['source']['type'] != 'local' or 'component_hash' in node:
                raise ValueError('candidate source is not exact frozen local source')
            actual = checked_path(node['source']['path'], contract['new_root'])
            expected = checked_path(references[name]['after'], contract['new_root'])
            if actual != expected or not actual.samefile(expected):
                raise ValueError('candidate node source differs')
            owner = expected
        normalized = dict(version=node.get('version', '*'), targets=sorted(node.get('targets', [])),
            dependencies=edges(node.get('dependencies', []), owner, references, aliases, contract['new_root']))
        if name in nodes:
            if name not in aliases or nodes[name] != normalized:
                raise ValueError('alias version/conditions/edges conflict')
        nodes[name] = normalized
        spellings[raw_name] = name
    direct = candidate['direct_dependencies']
    if len(direct) != len(set(direct)) or any(n not in spellings for n in direct):
        raise ValueError('duplicate or unresolved direct dependency')
    result = {}
    for field, before, after in (
        ('target', contract['target'], candidate['target']),
        ('lock_version', contract['lock_version'], candidate['version']),
        ('inventory', sorted(contract['expected_nodes']), sorted(nodes)),
        ('direct', contract['direct'], sorted(set(spellings[n] for n in direct))),
    ):
        if before != after:
            result[field] = dict(before=before, after=after)
    for name in sorted(set(nodes) & set(contract['expected_nodes'])):
        if nodes[name] != contract['expected_nodes'][name]:
            result[name] = dict(before=contract['expected_nodes'][name], after=nodes[name])
    return result


def cmake_differences(contract, candidate):
    """Keep native CMake names exact; check all four effective edge channels."""
    old = contract['old_description']['build_component_info']
    new = candidate['build_component_info']
    result = {}
    if set(old) != set(new):
        result['inventory'] = dict(missing=sorted(set(old)-set(new)), added=sorted(set(new)-set(old)))
    path_map = {str(Path(v['before']).resolve()): v['after'] for v in contract['references'].values()}
    for name in sorted(set(old) & set(new)):
        a, b = old[name], new[name]
        changes = {}
        for field in (*GRAPH_FIELDS, 'alias', 'target', 'prefix', 'type', 'lib'):
            if field not in a or field not in b:
                raise ValueError('missing effective CMake field: ' + field)
            left, right = a[field], b[field]
            if field in GRAPH_FIELDS:
                if not isinstance(left, list) or not isinstance(right, list):
                    raise ValueError('effective CMake edges must be lists')
                left, right = sorted(left), sorted(right)
            if left != right:
                changes[field] = dict(before=left, after=right)
        original = Path(a['dir'])
        expected = path_map.get(str(original.resolve()))
        if expected is None:
            expected = (Path(contract['new_root']) / original.relative_to(contract['old_root'])
                        if original.is_relative_to(contract['old_root']) else original)
        actual = Path(b['dir'])
        # Original SDK paths are permitted only by exact native-description identity.
        root = contract['new_root'] if Path(expected).is_relative_to(contract['new_root']) else expected
        checked = checked_path(actual, root)
        if checked != Path(expected).resolve() or not checked.samefile(expected):
            changes['dir'] = dict(before=str(expected), after=str(actual))
        if changes:
            result[name] = changes
    return result


def verify_solution(contract_path, expected_contract_sha256):
    """Only a fresh official new lock AND new CMake description can pass."""
    path = Path(contract_path)
    if path.is_symlink() or sha(path) != expected_contract_sha256:
        raise ValueError('strict graph contract hash drift')
    contract = json.loads(path.read_text())
    verify_frozen_inputs(contract)
    source = Path(contract['new_root'])
    lock_path = checked_path(source / 'dependencies.lock', source)
    description_path = checked_path(source / 'build/project_description.json', source)
    if sha(lock_path) == contract['pins'][str(Path(contract['old_root']) / 'dependencies.lock')]:
        raise ValueError('old lock is not a generated local solution')
    differences = dict(lock=lock_differences(contract, yaml.safe_load(lock_path.read_text())),
                       cmake=cmake_differences(contract, json.loads(description_path.read_text())))
    if any(differences.values()):
        raise ValueError('strict lock/CMake graph differences: ' + json.dumps(differences, sort_keys=True))
    verify_frozen_inputs(contract)
    return dict(status='strict_lock_and_cmake_graph_verified',
        contract_sha256=expected_contract_sha256, lock_sha256=sha(lock_path),
        description_sha256=sha(description_path), strict_graph_accepted=True, deployment_ready=False)
