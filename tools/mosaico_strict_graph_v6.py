"""V6: eight source-bound inactive local edges; never selected fake nodes.

Official OptionalRequirement evaluates the historical generated sdkconfig.json.
Future solve acceptance additionally requires the REAL candidate generated config
to retain the frozen boolean boundary and keep all eight edges inactive. Freeze
alone is only a preparation contract, never a solved graph or deployment gate.
"""
import copy
import json
import re
from pathlib import Path

import yaml
from idf_component_tools import debugger
import idf_component_tools.utils as official_utils
from idf_component_tools.manifest import if_parser, models
from tools import mosaico_strict_graph_v5 as previous
from tools.mosaico_strict_graph_v5 import (
    preparation, sha, inventory, checked_path, edge_identity, manifest_edges,
    NODE_FIELDS, HISTORY, ROOT_OVERRIDE, GIT_CONSTRAINTS, INACTIVE_IDENTITY,
    prove_history, prove_root_override, prove_git_constraint, prove_inactive_identity,
    identity, LOCK_FIELDS,
)
from tools.mosaico_strict_graph_v3 import plain_edge_shape, GRAPH_FIELDS

SPEC_PATH = Path(__file__).with_name('mosaico_strict_graph_v6_sources.json')
SPEC_SHA256 = 'a5cb79955c11a0048b9ec3feebcfaa730eaa4d9300049bd247c813d587d285d7'


def source_spec():
    if SPEC_PATH.is_symlink() or sha(SPEC_PATH) != SPEC_SHA256:
        raise ValueError('inactive local reviewed source spec drift')
    return json.loads(SPEC_PATH.read_text())


def official_engine(spec):
    modules = (debugger, if_parser, models)
    paths = {str(Path(m.__file__).resolve()): sha(Path(m.__file__).resolve()) for m in modules}
    for relative, digest in spec['official'].items():
        hits = [p for p in paths if p.endswith('/'+relative)]
        if len(hits) != 1 or paths[hits[0]] != digest:
            raise ValueError('inactive local official condition engine drift')
    if len(spec['official']) != len(modules):
        raise ValueError('inactive local official condition engine inventory differs')
    return paths


def config_context(json_path, text_path, root, boundary):
    """Use official JSON loader; never treat a missing CONFIG as false."""
    json_path = checked_path(json_path, root)
    text_path = checked_path(text_path, root)
    ctx = debugger.SdkconfigContext()
    ctx.update_from_file(json_path)
    if not isinstance(ctx.sdkconfig, dict):
        raise ValueError('inactive local config must be a dictionary')
    for key, expected in boundary.items():
        if type(expected) is not bool or type(ctx.sdkconfig.get(key)) is not bool:
            raise ValueError('inactive local missing/nonboolean effective config: '+key)
        if ctx.sdkconfig[key] is not expected:
            raise ValueError('inactive local config boundary changed: '+key)
        lines = [line for line in text_path.read_text().splitlines()
                 if line.startswith('CONFIG_'+key+'=') or line == '# CONFIG_'+key+' is not set']
        if lines != (['CONFIG_'+key+'=y'] if expected else ['# CONFIG_'+key+' is not set']):
            raise ValueError('inactive local generated/text config disagreement: '+key)
    return ctx


def evaluate_inactive(edge, ctx):
    token = debugger.KCONFIG_CONTEXT.set(ctx)
    try:
        # This invokes the real parser and AND/OR semantics, not ComponentRequirement's
        # permissive missing-key retry path. Every referenced symbol must be present.
        for symbol in re.findall(r'\$CONFIG\{([^}]+)\}', json.dumps(edge)):
            if symbol not in ctx.sdkconfig:
                raise ValueError('inactive local missing condition symbol: '+symbol)
        requirement = models.OptionalRequirement.model_validate({
            'rules': edge.get('rules', []), 'matches': edge.get('matches', [])})
        if requirement.version_spec_if_meet_conditions(edge.get('version', '*')) is not None:
            raise ValueError('inactive local condition became active: '+edge['name'])
    finally:
        debugger.KCONFIG_CONTEXT.reset(token)


def absent_local(name, before, after, references, description, old=None):
    forms = {name, 'espressif/'+name, 'espressif__'+name}
    if forms & set(references) or (old is not None and forms & set(old['dependencies'])):
        raise ValueError('inactive local selected node conflict: '+name)
    values = description['build_component_info']
    for key, node in values.items():
        identities = {key, str(node.get('alias', '')).removeprefix('idf::'),
                      str(node.get('target', '')).removeprefix('___idf_'),
                      str(node.get('lib', '')).removeprefix('__idf_')}
        if identities & forms:
            raise ValueError('inactive local CMake identity conflict: '+name)
        if node.get('dir') and Path(node['dir']).resolve() in {Path(before), Path(after)}:
            raise ValueError('inactive local CMake source conflict: '+name)
        if any(forms & set(node.get(field, [])) for field in GRAPH_FIELDS):
            raise ValueError('inactive local CMake incoming edge conflict: '+name)


def prove_inactive_locals(spec, old, references, description, old_root, new_root):
    official = official_engine(spec)
    owner = spec['owner']
    if owner not in references or owner not in old['dependencies']:
        raise ValueError('inactive local owner missing')
    ref = references[owner]
    if ref['provenance'] != old['dependencies'][owner]:
        raise ValueError('inactive local owner provenance differs')
    names = [t['name'] for t in spec['targets']]
    if len(names) != len(set(names)) or not names:
        raise ValueError('duplicate/empty inactive local proof inventory')
    old_root, new_root = Path(old_root), Path(new_root)
    config_json, config_text = old_root/'build/config/sdkconfig.json', old_root/'sdkconfig'
    if (sha(checked_path(config_json, old_root)) != spec['old_config_json_sha256']
            or sha(checked_path(config_text, old_root)) != spec['old_sdkconfig_sha256']):
        raise ValueError('inactive local original config hash drift')
    ctx = config_context(config_json, config_text, old_root, spec['config_boundary'])
    paths, declarations = {}, {}
    for side, root in (('before', old_root), ('after', new_root)):
        path = checked_path(ref[side], root)
        expected = checked_path(root/spec[side+'_owner'], root)
        if path != expected or not path.samefile(expected):
            raise ValueError('inactive local owner root differs')
        if inventory(path) != ref['files_'+side]:
            raise ValueError('inactive local complete owner content differs')
        manifest_path = checked_path(path/'idf_component.yml', root)
        if sha(manifest_path) != spec[side+'_manifest_sha256']:
            raise ValueError('inactive local owner manifest hash drift')
        declarations[side] = manifest_edges(yaml.safe_load(manifest_path.read_text()))
        paths[side] = str(path)
    owner_cmake = description['build_component_info'].get(owner)
    if not owner_cmake or checked_path(owner_cmake['dir'], old_root) != Path(paths['before']):
        raise ValueError('inactive local owner CMake source differs')
    for field, value in (('alias', 'idf::'+owner), ('target', '___idf_'+owner),
                         ('prefix', 'idf'), ('type', 'LIBRARY'), ('lib', '__idf_'+owner)):
        if owner_cmake.get(field) != value:
            raise ValueError('inactive local owner CMake identity differs')
    proofs = []
    for target in spec['targets']:
        name = target['name']
        locked = [e for e in old['dependencies'][owner].get('dependencies', []) if e['name'] == name]
        if locked != [target['locked_edge']]:
            raise ValueError('inactive local locked edge differs: '+name)
        expected_edge = dict(name=name, **target['declaration'])
        if (set(expected_edge) != {'name', 'path', 'rules'}
                or not expected_edge['rules'] or locked != [expected_edge]):
            raise ValueError('inactive local constraint/selector/visibility differs: '+name)
        evaluate_inactive(expected_edge, ctx)
        targets = {}
        for side, root in (('before', old_root), ('after', new_root)):
            hits = [e for e in declarations[side] if e['name'] == name]
            if hits != [expected_edge]:
                raise ValueError('inactive local original/candidate declaration differs: '+name)
            actual = checked_path(Path(paths[side])/expected_edge['path'], root)
            wanted = checked_path(root/target['relative'], root)
            if actual != wanted or not actual.samefile(wanted):
                raise ValueError('inactive local selector root differs: '+name)
            if inventory(actual) != target['files']:
                raise ValueError('inactive local complete target content drift: '+name)
            targets[side] = str(actual)
        absent_local(name, targets['before'], targets['after'], references, description, old)
        proofs.append(dict(owner=owner, name=name, before_owner=paths['before'],
            after_owner=paths['after'], before_target=targets['before'], after_target=targets['after'],
            declaration=copy.deepcopy(expected_edge), expected_shape=plain_edge_shape(expected_edge, name),
            target_files=copy.deepcopy(target['files']), original_inactive=True))
    return dict(proofs=proofs, config_boundary=copy.deepcopy(spec['config_boundary']),
        old_config_json=str(config_json), old_sdkconfig=str(config_text), official_pins=official,
        candidate_config_required='build/config/sdkconfig.json and sdkconfig; same boolean boundary; all inactive')


def edges(raw, owner, references, aliases, root, original=False, history=(),
          root_overrides=(), git_constraints=(), inactive_identities=(), inactive_locals=()):
    if not isinstance(raw, list) or any(not isinstance(e, dict) for e in raw):
        raise ValueError('dependencies must be a list of edge dictionaries')
    proofs = [p for p in inactive_locals
              if str(owner) == p['before_owner' if original else 'after_owner']]
    names = [p['name'] for p in proofs]
    if len(names) != len(set(names)):
        raise ValueError('duplicate inactive local proof')
    remaining = list(raw)
    additions = {}
    for proof in proofs:
        name = proof['name']
        if name in references or 'espressif/'+name in references:
            raise ValueError('inactive local selected reference conflict')
        candidates = [e for e in remaining if e.get('name') == name]
        if len(candidates) != 1:
            raise ValueError('inactive local missing/duplicate declaration: '+name)
        edge = candidates[0]
        if (set(edge)-{'name', 'version', 'path', 'public', 'require', 'rules', 'matches'}
                or 'path' not in edge or plain_edge_shape(edge, name) != proof['expected_shape']):
            raise ValueError('inactive local edge semantics/selector differs: '+name)
        actual = checked_path(Path(owner)/edge['path'], root)
        expected = checked_path(proof['before_target' if original else 'after_target'], root)
        if actual != expected or not actual.samefile(expected):
            raise ValueError('inactive local edge targets different source: '+name)
        if inventory(actual) != proof['target_files']:
            raise ValueError('inactive local edge target content drift: '+name)
        remaining.remove(edge)
        additions[name] = copy.deepcopy(proof['expected_shape'])
    result = previous.edges(remaining, owner, references, aliases, root, original,
                            history, root_overrides, git_constraints, inactive_identities)
    if set(result) & set(additions):
        raise ValueError('inactive local normalized collision')
    return dict(result, **additions)


def verify_frozen_inputs(contract):
    if contract.get('graph_revision') != 6:
        raise ValueError('unexpected V6 strict graph contract')
    previous.verify_frozen_inputs(dict(contract, graph_revision=5))
    old = yaml.safe_load((Path(contract['old_root'])/'dependencies.lock').read_text())
    proof = prove_inactive_locals(source_spec(), old, contract['references'],
        contract['old_description'], contract['old_root'], contract['new_root'])
    if proof != contract.get('inactive_local_sources'):
        raise ValueError('inactive local frozen proof differs')


def verify_candidate_config(contract):
    spec = source_spec()
    official_engine(spec)
    root = Path(contract['new_root'])
    ctx = config_context(root/'build/config/sdkconfig.json', root/'sdkconfig', root,
                         contract['inactive_local_sources']['config_boundary'])
    if ctx.sdkconfig.get('IDF_TARGET') != contract['target']:
        raise ValueError('inactive local candidate config target differs')
    for proof in contract['inactive_local_sources']['proofs']:
        evaluate_inactive(proof['declaration'], ctx)
    return dict(config_json_sha256=sha(root/'build/config/sdkconfig.json'),
                sdkconfig_sha256=sha(root/'sdkconfig'), inactive_edges=8)


def cmake_differences(contract, candidate):
    for p in contract.get('inactive_local_sources', {}).get('proofs', []):
        absent_local(p['name'], p['before_target'], p['after_target'],
                     contract['references'], candidate)
    return previous.cmake_differences(contract, candidate)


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
    inactive_local_sources = prove_inactive_locals(source_spec(), old, references, old_description, old_root, source)
    inactive_locals = inactive_local_sources['proofs']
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
                               root_overrides=root_overrides, inactive_identities=inactive_identities, inactive_locals=inactive_locals)
        try:
            original_edges = edges(before.get('dependencies', []), ref['before'], references, aliases,
                                   old_root, original=True, history=history, git_constraints=git_constraints, inactive_identities=inactive_identities, inactive_locals=inactive_locals)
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
    pins.update(inactive_local_sources['official_pins'])
    pins[inactive_local_sources['old_config_json']] = source_spec()['old_config_json_sha256']
    pins[inactive_local_sources['old_sdkconfig']] = source_spec()['old_sdkconfig_sha256']
    frozen = dict(schema=3, graph_revision=6, inactive_local_sources=inactive_local_sources, inactive_identity_proofs=inactive_identities, git_constraint_proofs=git_constraints, root_override_proofs=root_overrides, historical_substitutions=history, stage='prepared_graph_contract_not_solved', workspace=str(preparation.BUILDS.parents[2]),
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
