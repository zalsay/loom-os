"""V8: snapshot-specific reconciliation of five historical declarations.

Three empty lock records are NOT globally treated as authoritative empty
manifests. Two shadowed selectors are NOT globally ignored. Each exception
requires frozen owner/target content, old lock, original manifest, preparation
receipt and the effective historical CMake graph. No solve or device action.
"""
import copy
import json
import re
from pathlib import Path

import yaml
import idf_component_tools.utils as official_utils
from idf_component_tools.semver import match
from tools import mosaico_strict_graph_v6 as previous
from tools.mosaico_strict_graph_v6 import (
    preparation, sha, inventory, checked_path, edge_identity, manifest_edges,
    NODE_FIELDS, HISTORY, ROOT_OVERRIDE, GIT_CONSTRAINTS, INACTIVE_IDENTITY,
    prove_history, prove_root_override, prove_git_constraint, prove_inactive_identity,
    identity, LOCK_FIELDS, prove_inactive_locals, verify_candidate_config,
    cmake_differences,
)
from tools.mosaico_strict_graph_v3 import GRAPH_FIELDS

# Official idf_component_tools.semver.match takes (spec, version), not
# (version, spec). V7 is retained unchanged as the failed historical input.

SPEC_PATH = Path(__file__).with_name('mosaico_strict_graph_v7_sources.json')
SPEC_SHA256 = '3e434a4d5d7b77ecadc6033cf587ceee1a31d1df106e5a71a3093abf0e7f3651'


def source_spec():
    if SPEC_PATH.is_symlink() or sha(SPEC_PATH) != SPEC_SHA256:
        raise ValueError('historical declaration spec drift')
    return json.loads(SPEC_PATH.read_text())


def snapshot_inputs(spec, old, references, description, old_root, new_root):
    """Bind supplied dictionaries to the immutable lock/receipt/description."""
    if spec.get('schema') != 1:
        raise ValueError('historical declaration spec schema differs')
    for path, expected in (
        (old_root/'dependencies.lock', spec['old_lock_sha256']),
        (old_root/'build/project_description.json', spec['old_description_sha256']),
        (new_root.parent/'LOCAL.DEPENDENCIES.json', spec['receipt_sha256']),
    ):
        checked_path(path, old_root if path.is_relative_to(old_root) else new_root.parent)
        if sha(path) != expected:
            raise ValueError('historical declaration snapshot pin drift')
    if (yaml.safe_load((old_root/'dependencies.lock').read_text()) != old
            or json.loads((old_root/'build/project_description.json').read_text()) != description):
        raise ValueError('historical declaration supplied snapshot differs')
    receipt = json.loads((new_root.parent/'LOCAL.DEPENDENCIES.json').read_text())
    expected_refs = {}
    for name, row in receipt['components'].items():
        expected_refs[name] = dict(before=str(old_root/preparation.reviewed.component_path(name)),
            after=str(new_root/row['relative']), files_before=row['files_before'],
            files_after=row['files_after'], provenance=old['dependencies'][name])
    for name, row in receipt['local_components'].items():
        if name in expected_refs:
            raise ValueError('historical declaration receipt collision')
        expected_refs[name] = dict(before=str(old_root/row['original_relative']),
            after=str(new_root/row['relative']), files_before=row['files_before'],
            files_after=row['files_after'], provenance=old['dependencies'][name])
    if references != expected_refs:
        raise ValueError('historical declaration reference provenance differs')


def prove_declarations(spec, old, references, description, old_root, new_root):
    old_root, new_root = Path(old_root), Path(new_root)
    snapshot_inputs(spec, old, references, description, old_root, new_root)
    rows = spec['owners']
    if not rows or len({row['name'] for row in rows}) != len(rows):
        raise ValueError('historical declaration duplicate/empty owners')
    checked = set()

    def source(name, side):
        ref = references[name]
        root = old_root if side == 'before' else new_root
        path = checked_path(ref[side], root)
        if (name, side) not in checked:
            if inventory(path) != ref['files_'+side]:
                raise ValueError('historical declaration complete source drift: '+name)
            checked.add((name, side))
        return path

    proofs = []
    for row in rows:
        name = row['name']
        if (name not in references or old['dependencies'].get(name) != row['node']
                or references[name]['provenance'] != row['node']):
            raise ValueError('historical declaration original node differs: '+name)
        paths, manifests = {}, {}
        for side, root in (('before', old_root), ('after', new_root)):
            path = source(name, side)
            if path != checked_path(root/row[side], root):
                raise ValueError('historical declaration owner root differs')
            manifest = checked_path(path/'idf_component.yml', root)
            data = yaml.safe_load(manifest.read_text())
            if sha(manifest) != row[side+'_sha256'] or data != row[side+'_manifest']:
                raise ValueError('historical declaration manifest differs')
            paths[side], manifests[side] = path, data
        cmake = description['build_component_info'].get(name)
        if not cmake or checked_path(cmake['dir'], old_root) != paths['before']:
            raise ValueError('historical declaration effective CMake root differs')
        if {key:cmake.get(key) for key in row['cmake']} != row['cmake']:
            raise ValueError('historical declaration effective CMake fields differ')
        original_raw = manifest_edges(manifests['before'])
        locked_raw = row['node'].get('dependencies', [])
        if row['kind'] == 'omitted':
            if locked_raw != [] or not original_raw:
                raise ValueError('historical omitted record no longer exact empty lock')
        elif row['kind'] == 'shadowed':
            if locked_raw != original_raw:
                raise ValueError('historical shadowed original lock/declaration differs')
            shadow = row['shadowed']; target = shadow['name']
            hits = [edge for edge in original_raw if edge['name'] == target]
            if len(hits) != 1 or set(hits[0]) != {'name', 'path'}:
                raise ValueError('historical shadowed selector declaration differs')
            alternate = checked_path(paths['before']/hits[0]['path'], old_root)
            if (alternate != checked_path(old_root/shadow['relative'], old_root)
                    or inventory(alternate) != shadow['files']):
                raise ValueError('historical shadowed complete alternate source differs')
            chosen = source(target, 'before')
            if chosen == alternate:
                raise ValueError('historical shadowed selector no longer distinct')
            actual = description['build_component_info'].get(target)
            if not actual or checked_path(actual['dir'], old_root) != chosen:
                raise ValueError('historical shadowed effective target differs')
            for side, root in (('before', old_root), ('after', new_root)):
                main = checked_path(root/'main/idf_component.yml', root)
                if sha(main) != spec['main_'+side+'_sha256']:
                    raise ValueError('historical shadowed main manifest drift')
                declaration = yaml.safe_load(main.read_text())['dependencies'][target]
                if declaration != spec['display_main_'+side]:
                    raise ValueError('historical shadowed main declaration differs')
                selectors = [key for key in ('path','override_path') if key in declaration]
                if len(selectors) != 1 or checked_path(main.parent/declaration[selectors[0]], root) != source(target, side):
                    raise ValueError('historical shadowed main selector differs')
            # The frozen rule is active in the effective historical configuration.
            ctx = previous.config_context(old_root/'build/config/sdkconfig.json', old_root/'sdkconfig',
                old_root, {'ESP_BOARD_DEV_DISPLAY_LCD_SUPPORT': True})
            token = previous.debugger.KCONFIG_CONTEXT.set(ctx)
            try:
                requirement = previous.models.OptionalRequirement.model_validate({
                    key:spec['display_main_before'][key] for key in ('rules','matches')
                    if key in spec['display_main_before']})
                if requirement.version_spec_if_meet_conditions('*') is None:
                    raise ValueError('historical shadowed main rule inactive')
            finally:
                previous.debugger.KCONFIG_CONTEXT.reset(token)
            # Only this exact historical edge is rebased; the original record is
            # preserved in the proof, not rewritten on disk or generally ignored.
            original_raw = copy.deepcopy(original_raw)
            next(edge for edge in original_raw if edge['name'] == target)['path'] = str(chosen)
        else:
            raise ValueError('unknown historical declaration reconciliation kind')
        normalized = previous.edges(original_raw, paths['before'], references, [], old_root, original=True)
        after_raw = manifest_edges(manifests['after'])
        candidate = previous.edges(after_raw, paths['after'], references, [], new_root)
        if normalized != candidate:
            raise ValueError('historical declaration original/candidate semantic difference')
        managed = {'public':set(), 'private':set()}
        for target, edge in normalized.items():
            if edge['rules'] or edge['matches']:
                raise ValueError('historical declaration unreviewed conditional edge')
            if target == 'idf':
                if not match(edge['version'], old['dependencies']['idf']['version']):
                    raise ValueError('historical declaration special idf version differs')
                continue
            if target not in references:
                raise ValueError('historical declaration selected target missing')
            for side in ('before','after'):
                source(target, side)
            node = references[target]['provenance']
            if edge['version'] != '*' and not match(edge['version'], node['version']):
                raise ValueError('historical declaration target version differs')
            target_cmake = description['build_component_info'].get(target.replace('/','__'))
            if not target_cmake or checked_path(target_cmake['dir'], old_root) != source(target,'before'):
                raise ValueError('historical declaration target CMake source differs')
            if edge['require'] not in managed:
                raise ValueError('historical declaration visibility not reviewed')
            managed[edge['require']].add(target.replace('/','__'))
        if (managed['public'] != set(cmake['managed_reqs'])
                or managed['private'] != set(cmake['managed_priv_reqs'])):
            raise ValueError('historical declaration managed CMake channels differ')
        proofs.append(dict(owner=name, kind=row['kind'], before_owner=str(paths['before']),
            after_owner=str(paths['after']), locked_raw=copy.deepcopy(locked_raw),
            candidate_raw=after_raw, normalized=normalized,
            original_manifest_sha256=row['before_sha256'], candidate_manifest_sha256=row['after_sha256']))
    return proofs


def edges(raw, owner, references, aliases, root, original=False, history=(),
          root_overrides=(), git_constraints=(), inactive_identities=(), inactive_locals=(),
          declaration_proofs=()):
    hits = [proof for proof in declaration_proofs
            if str(owner) == proof['before_owner' if original else 'after_owner']]
    if len(hits) > 1:
        raise ValueError('duplicate historical declaration proof')
    if hits and original:
        proof = hits[0]
        if raw != proof['locked_raw']:
            raise ValueError('historical declaration locked edges drift')
        return copy.deepcopy(proof['normalized'])
    return previous.edges(raw, owner, references, aliases, root, original, history,
                          root_overrides, git_constraints, inactive_identities, inactive_locals)


def verify_frozen_inputs(contract):
    if contract.get('graph_revision') != 8:
        raise ValueError('unexpected V8 strict graph contract')
    previous.verify_frozen_inputs(dict(contract, graph_revision=6))
    old = yaml.safe_load((Path(contract['old_root'])/'dependencies.lock').read_text())
    proofs = prove_declarations(source_spec(), old, contract['references'],
        contract['old_description'], contract['old_root'], contract['new_root'])
    if proofs != contract.get('declaration_proofs'):
        raise ValueError('historical declaration frozen proof differs')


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
    description = old_root / 'build/project_description.json'
    old_description = json.loads(description.read_text())
    history = [prove_history(HISTORY, old, references, old_description, old_root, source)]
    root_overrides = [prove_root_override(ROOT_OVERRIDE, old, references, old_description, old_root, source)]
    git_constraints = [prove_git_constraint(s, old, references, old_description, old_root, source)
                       for s in GIT_CONSTRAINTS]
    inactive_identities = [prove_inactive_identity(INACTIVE_IDENTITY, old, references, old_description, old_root, source)]
    inactive_local_sources = prove_inactive_locals(previous.source_spec(), old, references, old_description, old_root, source)
    inactive_locals = inactive_local_sources['proofs']
    declaration_proofs = prove_declarations(source_spec(), old, references, old_description, old_root, source)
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
        expected_edges = edges(manifest_edges(data), ref['after'], references, aliases, source,
                               root_overrides=root_overrides, inactive_identities=inactive_identities, inactive_locals=inactive_locals, declaration_proofs=declaration_proofs)
        try:
            original_edges = edges(before.get('dependencies', []), ref['before'], references, aliases,
                                   old_root, original=True, history=history, git_constraints=git_constraints, inactive_identities=inactive_identities, inactive_locals=inactive_locals, declaration_proofs=declaration_proofs)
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
    pins = {str(old_path): sha(old_path), str(receipt_path): receipt_sha256,
            str(Path(__file__).resolve()): sha(Path(__file__).resolve())}
    for proof in root_overrides:
        pins[proof['before_main_manifest']] = proof['main_before_sha256']
    for proof in history:
        pins[str(Path(proof['before_owner']) / 'idf_component.yml')] = proof['before_manifest_sha256']
    description = old_root / 'build/project_description.json'
    pins[str(description)] = receipt['old_description_sha256']
    metadata_index = Path(receipt['metadata_index'])
    pins[str(metadata_index)] = receipt['metadata_index_sha256']
    for name, digest in receipt['metadata_body_sha256'].items():
        pins[str(metadata_index.parent / 'followed' / (name.replace('/', '__') + '.body'))] = digest
    for relative, data in receipt['manifests'].items():
        pins[str(source / relative)] = data['after']
    pins[str(Path(previous.__file__).resolve())] = sha(Path(previous.__file__).resolve())
    pins[str(Path(official_utils.__file__).resolve())] = INACTIVE_IDENTITY['official_utils_sha256']
    pins[str(Path(previous.previous.__file__).resolve())] = sha(Path(previous.previous.__file__).resolve())
    pins[str(Path(previous.previous.previous.__file__).resolve())] = sha(Path(previous.previous.previous.__file__).resolve())
    pins[str(SPEC_PATH.resolve())] = SPEC_SHA256
    for module_name in ('mosaico_strict_graph_v7.py', 'mosaico_strict_graph_v2.py', 'mosaico_strict_graph_v3.py', 'mosaico_strict_graph_v4.py', 'mosaico_strict_graph_v5.py', 'mosaico_strict_graph_v6.py', 'mosaico_strict_graph_v6_sources.json'):
        module_path = Path(__file__).with_name(module_name)
        pins[str(module_path)] = sha(module_path)
    pins.update(inactive_local_sources['official_pins'])
    pins[inactive_local_sources['old_config_json']] = previous.source_spec()['old_config_json_sha256']
    pins[inactive_local_sources['old_sdkconfig']] = previous.source_spec()['old_sdkconfig_sha256']
    frozen = dict(schema=3, graph_revision=8, declaration_proofs=declaration_proofs, inactive_local_sources=inactive_local_sources, inactive_identity_proofs=inactive_identities, git_constraint_proofs=git_constraints, root_override_proofs=root_overrides, historical_substitutions=history, stage='prepared_graph_contract_not_solved', workspace=str(preparation.BUILDS.parents[2]),
        old_root=str(old_root), new_root=str(source), aliases=aliases, references=references,
        expected_nodes=expected, direct=sorted(old['direct_dependencies']),
        target=old['target'], lock_version=old['version'], pins=pins,
        old_description=old_description,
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
            dependencies=edges(node.get('dependencies', []), owner, references, aliases, contract['new_root'],
                               root_overrides=contract.get('root_override_proofs', ()),
                               inactive_identities=contract.get('inactive_identity_proofs', ()),
                               inactive_locals=contract.get('inactive_local_sources', {}).get('proofs', ())))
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



def verify_solution(contract_path, expected_contract_sha256):
    """Both new official outputs are required; inactive names cannot add nodes."""
    path = Path(contract_path)
    if path.is_symlink() or sha(path) != expected_contract_sha256:
        raise ValueError('strict graph contract hash drift')
    contract = json.loads(path.read_text())
    verify_frozen_inputs(contract)
    source = Path(contract['new_root'])
    lock_path = checked_path(source/'dependencies.lock', source)
    description_path = checked_path(source/'build/project_description.json', source)
    if sha(lock_path) == contract['pins'][str(Path(contract['old_root'])/'dependencies.lock')]:
        raise ValueError('old lock is not a generated local solution')
    effective_config = verify_candidate_config(contract)
    differences = dict(lock=lock_differences(contract, yaml.safe_load(lock_path.read_text())),
        cmake=cmake_differences(contract, json.loads(description_path.read_text())))
    if any(differences.values()):
        raise ValueError('strict lock/CMake graph differences: '+json.dumps(differences, sort_keys=True))
    verify_frozen_inputs(contract)
    if verify_candidate_config(contract) != effective_config:
        raise ValueError('candidate effective config changed during verification')
    return dict(status='strict_lock_and_cmake_graph_verified',
        contract_sha256=expected_contract_sha256, lock_sha256=sha(lock_path),
        description_sha256=sha(description_path), effective_config=effective_config, strict_graph_accepted=True, deployment_ready=False)
