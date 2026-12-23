"""V5: one source-proven inactive registry identity, not a namespace policy.

Retains V4 Git/local proofs and strict generated-lock AND CMake checks.
No configuration, downloads, lock edits, compilation or device operations.
"""
import copy
import json
import re
from pathlib import Path
import yaml
import idf_component_tools.utils as official_utils
from tools import mosaico_strict_graph_v4 as previous
from tools.mosaico_strict_graph_v4 import (
    preparation, sha, inventory, checked_path, edge_identity, manifest_edges,
    NODE_FIELDS, HISTORY, ROOT_OVERRIDE, GIT_CONSTRAINTS,
    prove_history, prove_root_override, prove_git_constraint, cmake_differences,
)
from tools.mosaico_strict_graph_v3 import LOCK_FIELDS, identity, plain_edge_shape

INACTIVE_IDENTITY = dict(
    owner='tda-2030/claw_video', raw='esp_ipa', canonical='espressif/esp_ipa',
    before_owner='managed_components/tda-2030__claw_video',
    after_owner='vendor/loom_frozen_components/tda-2030__claw_video',
    before_manifest_sha256='81c0124cb0231df83daa2bbdf80dc5759552fedcbc3c5861a59034ce7b5735d7',
    after_manifest_sha256='3c0255a6a4f0864f257c5e143db286d56beaf342e4779b12ba88d0da69ff5a7b',
    declaration=dict(version='2.3.*', rules=[{'if': 'target in [esp32p4]'}]),
    locked_edge=dict(name='espressif/esp_ipa', version='2.3.*', require='private',
        registry_url='https://components.espressif.com', rules=[{'if': 'target in [esp32p4]'}]),
    target='esp32s31', excluded_targets=['esp32p4'],
    official_utils_sha256='82f746e25e0c261ec89e99661def377116dc0dcb4d39b7911fe5067caebbd29c',
)


def absent_target(raw, canonical, references, description):
    spellings = {raw, canonical, canonical.replace('/', '__')}
    if spellings & set(references):
        raise ValueError('inactive identity selected reference conflict')
    for key, node in description['build_component_info'].items():
        if (key in spellings or any(node.get(field) in {prefix+s for s in spellings}
                for field, prefix in (('alias','idf::'),('target','___idf_'),('lib','__idf_')))):
            raise ValueError('inactive identity effective CMake conflict')


def prove_inactive_identity(spec, old, references, description, old_root, new_root):
    """Only one exact conditional owner edge can use the official spelling."""
    raw, canonical, owner = spec['raw'], spec['canonical'], spec['owner']
    official_path = Path(official_utils.__file__).resolve()
    if (sha(official_path) != spec['official_utils_sha256']
            or raw in ('idf','espressif/idf') or '/' in raw
            or canonical != 'espressif/' + raw
            or official_utils.canonical_component_name(raw) != canonical
            or official_utils.canonical_component_name('idf') != 'idf'):
        raise ValueError('inactive identity official namespace differs')
    if (old['target'] != spec['target'] or spec['target'] in spec['excluded_targets']
            or spec['declaration'].get('rules') != [
                {'if':'target in [' + ', '.join(spec['excluded_targets']) + ']'}]):
        raise ValueError('inactive identity target/condition differs')
    if owner not in references or owner not in old['dependencies']:
        raise ValueError('inactive identity owner missing')
    ref = references[owner]
    if ref['provenance'] != old['dependencies'][owner]:
        raise ValueError('inactive identity owner provenance differs')
    absent_target(raw, canonical, references, description)
    if {raw, canonical, canonical.replace('/', '__')} & set(old['dependencies']):
        raise ValueError('inactive identity old selected node conflict')
    locked = [e for e in old['dependencies'][owner].get('dependencies', [])
              if e.get('name') in (raw, canonical)]
    if locked != [spec['locked_edge']]:
        raise ValueError('inactive identity locked edge differs')
    expected = plain_edge_shape(spec['locked_edge'], canonical)
    if (expected != plain_edge_shape(dict(name=canonical, **spec['declaration']), canonical)
            or set(spec['declaration']) - {'version','rules'}):
        raise ValueError('inactive identity constraint/visibility/selector differs')
    paths = {}
    for side, root in (('before', old_root), ('after', new_root)):
        path = checked_path(ref[side], root)
        wanted = checked_path(Path(root)/spec[side+'_owner'], root)
        if path != wanted or not path.samefile(wanted):
            raise ValueError('inactive identity owner root differs')
        if inventory(path) != ref['files_'+side]:
            raise ValueError('inactive identity complete owner content differs')
        manifest = checked_path(path/'idf_component.yml', root)
        if sha(manifest) != spec[side+'_manifest_sha256']:
            raise ValueError('inactive identity owner manifest hash differs')
        declared = [e for e in manifest_edges(yaml.safe_load(manifest.read_text()))
                    if e['name'] in (raw, canonical)]
        if declared != [dict(name=raw, **spec['declaration'])]:
            raise ValueError('inactive identity original/candidate declaration differs')
        paths[side] = str(path)
    key = owner.replace('/', '__')
    cmake = description['build_component_info'].get(key)
    if cmake is None:
        raise ValueError('inactive identity owner CMake node missing')
    cmake_root = checked_path(cmake['dir'], old_root)
    if cmake_root != Path(paths['before']) or not cmake_root.samefile(paths['before']):
        raise ValueError('inactive identity owner CMake root differs')
    for field, value in (('alias','idf::'+key),('target','___idf_'+key),
                         ('prefix','idf'),('type','LIBRARY'),('lib','__idf_'+key)):
        if cmake.get(field) != value:
            raise ValueError('inactive identity owner CMake identity differs')
    return dict(owner=owner, before_owner=paths['before'], after_owner=paths['after'],
        raw=raw, canonical=canonical, expected_shape=expected,
        official_utils_path=str(official_path), effective_cmake=copy.deepcopy(cmake),
        spec=copy.deepcopy(spec))


def edges(raw, owner, references, aliases, root, original=False, history=(),
          root_overrides=(), git_constraints=(), inactive_identities=()):
    # V4 checks source selectors, ambiguity and all unreviewed fields first.
    result = previous.edges(raw, owner, references, aliases, root, original,
                            history, root_overrides, git_constraints)
    proofs = [p for p in inactive_identities
              if str(owner) == p['before_owner' if original else 'after_owner']]
    seen = set()
    for proof in proofs:
        short, full = proof['raw'], proof['canonical']
        if (short, full) in seen:
            raise ValueError('duplicate inactive identity proof')
        seen.add((short, full))
        if {short, full, full.replace('/', '__')} & set(references):
            raise ValueError('inactive identity selected reference conflict')
        candidates = [e for e in raw if e['name'] in (short, full)]
        if len(candidates) != 1:
            raise ValueError('inactive identity missing/duplicate qualified-unqualified edge')
        edge = candidates[0]
        name = edge_identity(edge['name'], references, aliases)
        allowed = {short, full} if not original else {full}
        if edge['name'] not in allowed or result[name] != dict(proof['expected_shape'], name=name):
            raise ValueError('inactive identity edge semantics differ')
        if set(edge) & {'git','path','override_path','service_url'}:
            raise ValueError('inactive identity selector differs')
        if name != full and full in result:
            raise ValueError('inactive identity collision; never merge')
        del result[name]
        result[full] = copy.deepcopy(proof['expected_shape'])
    return result


def verify_frozen_inputs(contract):
    if contract.get('graph_revision') != 5:
        raise ValueError('unexpected V5 strict graph contract')
    inherited = dict(contract, graph_revision=4)
    previous.verify_frozen_inputs(inherited)
    old = yaml.safe_load((Path(contract['old_root'])/'dependencies.lock').read_text())
    proofs = [prove_inactive_identity(INACTIVE_IDENTITY, old, contract['references'],
              contract['old_description'], contract['old_root'], contract['new_root'])]
    if proofs != contract.get('inactive_identity_proofs'):
        raise ValueError('inactive identity frozen proofs differ')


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
                               root_overrides=root_overrides, inactive_identities=inactive_identities)
        try:
            original_edges = edges(before.get('dependencies', []), ref['before'], references, aliases,
                                   old_root, original=True, history=history, git_constraints=git_constraints, inactive_identities=inactive_identities)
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
    frozen = dict(schema=3, graph_revision=5, inactive_identity_proofs=inactive_identities, git_constraint_proofs=git_constraints, root_override_proofs=root_overrides, historical_substitutions=history, stage='prepared_graph_contract_not_solved', workspace=str(preparation.BUILDS.parents[2]),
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
                               inactive_identities=contract.get('inactive_identity_proofs', ())))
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
    differences = dict(lock=lock_differences(contract, yaml.safe_load(lock_path.read_text())),
        cmake=cmake_differences(contract, json.loads(description_path.read_text())))
    if any(differences.values()):
        raise ValueError('strict lock/CMake graph differences: '+json.dumps(differences, sort_keys=True))
    verify_frozen_inputs(contract)
    return dict(status='strict_lock_and_cmake_graph_verified',
        contract_sha256=expected_contract_sha256, lock_sha256=sha(lock_path),
        description_sha256=sha(description_path), strict_graph_accepted=True, deployment_ready=False)

