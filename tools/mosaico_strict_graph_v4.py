"""V4: recover local semver only with exact owner/edge/source evidence.

The frozen V3 root/history and two-output checks stay intact. This module
never configures, builds, downloads, changes a lock, or authorizes a device.
"""
import copy
import json
from pathlib import Path

import yaml
from idf_component_tools.semver import match
from tools import mosaico_strict_graph_v3 as previous
from tools.mosaico_strict_graph_v3 import (
    preparation, sha, inventory, checked_path, edge_identity, visibility,
    manifest_edges, NODE_FIELDS, HISTORY, ROOT_OVERRIDE,
    prove_history, prove_root_override, lock_differences, cmake_differences,
)

# Snapshot-specific, reviewed incoming edges. No wildcard replacement policy.
GIT_CONSTRAINTS = json.loads(r'''[
  {
    "owner": "mosaico_module_camera",
    "target": "esp-mosaico-bsp",
    "before_owner": "managed_components/mosaico_module_camera",
    "after_owner": "vendor/loom_frozen_components/mosaico_module_camera",
    "before_target": "managed_components/esp-mosaico-bsp",
    "after_target": "vendor/loom_frozen_components/esp-mosaico-bsp",
    "locked_edge": {
      "git": "https://github.com/esp-mosaico/esp-mosaico-bsp.git",
      "name": "esp-mosaico-bsp",
      "path": "components/esp-mosaico-bsp",
      "version": "91e5e0b1aeb49d59697bb2db0f243d3463a786e6"
    },
    "target_source": {
      "git": "https://github.com/esp-mosaico/esp-mosaico-bsp.git",
      "path": "components/esp-mosaico-bsp",
      "type": "git"
    },
    "target_revision": "91e5e0b1aeb49d59697bb2db0f243d3463a786e6",
    "component_hash": "4d554ce060e9f4b048528a7b8ea808ef09a4a0df83b7357ec799dddb92d58ba9",
    "before_owner_sha256": "2e883ddf3d981a769d84e49dfcd620dc0ffc8d6232658d82493d3e75acf5a9f1",
    "before_target_sha256": "ea83395cf3c437e5e868e3a83ab925b544a4cfa2a1e46b1c86de3f9f0756d6a0",
    "before_declaration": {
      "version": "^0.2",
      "override_path": "../esp-mosaico-bsp"
    },
    "after_owner_sha256": "2e883ddf3d981a769d84e49dfcd620dc0ffc8d6232658d82493d3e75acf5a9f1",
    "after_target_sha256": "f2e22a226336068fed82bcff968f9ec515e15a5a052351f13c09c025dfb72980",
    "after_declaration": {
      "version": "^0.2",
      "override_path": "../esp-mosaico-bsp"
    },
    "target_version": "0.2.0"
  },
  {
    "owner": "mosaico_module_camera",
    "target": "mosaico_module_mgr",
    "before_owner": "managed_components/mosaico_module_camera",
    "after_owner": "vendor/loom_frozen_components/mosaico_module_camera",
    "before_target": "managed_components/mosaico_module_mgr",
    "after_target": "vendor/loom_frozen_components/mosaico_module_mgr",
    "locked_edge": {
      "git": "https://github.com/esp-mosaico/esp-mosaico-bsp.git",
      "name": "mosaico_module_mgr",
      "path": "components/mosaico_module_mgr",
      "public": true,
      "version": "91e5e0b1aeb49d59697bb2db0f243d3463a786e6"
    },
    "target_source": {
      "git": "https://github.com/esp-mosaico/esp-mosaico-bsp.git",
      "path": "components/mosaico_module_mgr",
      "type": "git"
    },
    "target_revision": "91e5e0b1aeb49d59697bb2db0f243d3463a786e6",
    "component_hash": "a8954bc6f445dfdfab66d63927718c5fcb1ea5c294db3a62f1ddc2103d8b03f9",
    "before_owner_sha256": "2e883ddf3d981a769d84e49dfcd620dc0ffc8d6232658d82493d3e75acf5a9f1",
    "before_target_sha256": "1bce508918a5693ec880f6917bb1bc85aa3eae9743b1275b15128e0ae46b2e7b",
    "before_declaration": {
      "version": "^0.1",
      "public": true,
      "override_path": "../mosaico_module_mgr"
    },
    "after_owner_sha256": "2e883ddf3d981a769d84e49dfcd620dc0ffc8d6232658d82493d3e75acf5a9f1",
    "after_target_sha256": "1bce508918a5693ec880f6917bb1bc85aa3eae9743b1275b15128e0ae46b2e7b",
    "after_declaration": {
      "version": "^0.1",
      "public": true,
      "override_path": "../mosaico_module_mgr"
    },
    "target_version": "0.1.0"
  },
  {
    "owner": "mosaico_module_interact",
    "target": "esp-mosaico-bsp",
    "before_owner": "managed_components/mosaico_module_interact",
    "after_owner": "vendor/loom_frozen_components/mosaico_module_interact",
    "before_target": "managed_components/esp-mosaico-bsp",
    "after_target": "vendor/loom_frozen_components/esp-mosaico-bsp",
    "locked_edge": {
      "git": "https://github.com/esp-mosaico/esp-mosaico-bsp.git",
      "name": "esp-mosaico-bsp",
      "path": "components/esp-mosaico-bsp",
      "public": true,
      "version": "91e5e0b1aeb49d59697bb2db0f243d3463a786e6"
    },
    "target_source": {
      "git": "https://github.com/esp-mosaico/esp-mosaico-bsp.git",
      "path": "components/esp-mosaico-bsp",
      "type": "git"
    },
    "target_revision": "91e5e0b1aeb49d59697bb2db0f243d3463a786e6",
    "component_hash": "4d554ce060e9f4b048528a7b8ea808ef09a4a0df83b7357ec799dddb92d58ba9",
    "before_owner_sha256": "4ec9bf7c5ff9e801f131a92422dff4e3432aba9d627f7483a9eb63cdfb709b4f",
    "before_target_sha256": "ea83395cf3c437e5e868e3a83ab925b544a4cfa2a1e46b1c86de3f9f0756d6a0",
    "before_declaration": {
      "version": "^0.2",
      "public": true,
      "override_path": "../esp-mosaico-bsp"
    },
    "after_owner_sha256": "f18c385122c566c7be5270b60d06f9dde63c6c69e32b8dd8128dbb7da7397d8a",
    "after_target_sha256": "f2e22a226336068fed82bcff968f9ec515e15a5a052351f13c09c025dfb72980",
    "after_declaration": {
      "version": "^0.2",
      "public": true,
      "override_path": "../esp-mosaico-bsp"
    },
    "target_version": "0.2.0"
  },
  {
    "owner": "mosaico_module_interact",
    "target": "mosaico_module_mgr",
    "before_owner": "managed_components/mosaico_module_interact",
    "after_owner": "vendor/loom_frozen_components/mosaico_module_interact",
    "before_target": "managed_components/mosaico_module_mgr",
    "after_target": "vendor/loom_frozen_components/mosaico_module_mgr",
    "locked_edge": {
      "git": "https://github.com/esp-mosaico/esp-mosaico-bsp.git",
      "name": "mosaico_module_mgr",
      "path": "components/mosaico_module_mgr",
      "public": true,
      "version": "91e5e0b1aeb49d59697bb2db0f243d3463a786e6"
    },
    "target_source": {
      "git": "https://github.com/esp-mosaico/esp-mosaico-bsp.git",
      "path": "components/mosaico_module_mgr",
      "type": "git"
    },
    "target_revision": "91e5e0b1aeb49d59697bb2db0f243d3463a786e6",
    "component_hash": "a8954bc6f445dfdfab66d63927718c5fcb1ea5c294db3a62f1ddc2103d8b03f9",
    "before_owner_sha256": "4ec9bf7c5ff9e801f131a92422dff4e3432aba9d627f7483a9eb63cdfb709b4f",
    "before_target_sha256": "1bce508918a5693ec880f6917bb1bc85aa3eae9743b1275b15128e0ae46b2e7b",
    "before_declaration": {
      "version": "^0.1",
      "public": true,
      "override_path": "../mosaico_module_mgr"
    },
    "after_owner_sha256": "f18c385122c566c7be5270b60d06f9dde63c6c69e32b8dd8128dbb7da7397d8a",
    "after_target_sha256": "1bce508918a5693ec880f6917bb1bc85aa3eae9743b1275b15128e0ae46b2e7b",
    "after_declaration": {
      "version": "^0.1",
      "public": true,
      "override_path": "../mosaico_module_mgr"
    },
    "target_version": "0.1.0"
  },
  {
    "owner": "mosaico_module_interact",
    "target": "espressif/touch_button",
    "before_owner": "managed_components/mosaico_module_interact",
    "after_owner": "vendor/loom_frozen_components/mosaico_module_interact",
    "before_target": "managed_components/espressif__touch_button",
    "after_target": "vendor/loom_frozen_components/espressif__touch_button",
    "locked_edge": {
      "git": "https://github.com/esp-mosaico/esp-mosaico-bsp.git",
      "name": "espressif/touch_button",
      "path": "components/touch_button",
      "version": "91e5e0b1aeb49d59697bb2db0f243d3463a786e6"
    },
    "target_source": {
      "git": "https://github.com/esp-mosaico/esp-mosaico-bsp.git",
      "path": "components/touch_button",
      "type": "git"
    },
    "target_revision": "91e5e0b1aeb49d59697bb2db0f243d3463a786e6",
    "component_hash": "3325bc081684f047c230e5a781213deaadc167e3364b9e6b8397da1bf4a9e444",
    "before_owner_sha256": "4ec9bf7c5ff9e801f131a92422dff4e3432aba9d627f7483a9eb63cdfb709b4f",
    "before_target_sha256": "fd8659b38ebf1d492e10e268dfd110ee39791c8c9acfa7aa3ec995dfd4a57cc4",
    "before_declaration": {
      "version": "^1.0",
      "path": "../touch_button"
    },
    "after_owner_sha256": "f18c385122c566c7be5270b60d06f9dde63c6c69e32b8dd8128dbb7da7397d8a",
    "after_target_sha256": "bdda7831364dcd6f1663453c05bebe58f2a255e61ff492f5151b20ff5489fd22",
    "after_declaration": {
      "version": "^1.0",
      "override_path": "../espressif__touch_button"
    },
    "target_version": "1.0.0",
    "missing_before_selector": "managed_components/touch_button"
  },
  {
    "owner": "mosaico_module_mgr",
    "target": "esp-mosaico-bsp",
    "before_owner": "managed_components/mosaico_module_mgr",
    "after_owner": "vendor/loom_frozen_components/mosaico_module_mgr",
    "before_target": "managed_components/esp-mosaico-bsp",
    "after_target": "vendor/loom_frozen_components/esp-mosaico-bsp",
    "locked_edge": {
      "git": "https://github.com/esp-mosaico/esp-mosaico-bsp.git",
      "name": "esp-mosaico-bsp",
      "path": "components/esp-mosaico-bsp",
      "public": true,
      "version": "91e5e0b1aeb49d59697bb2db0f243d3463a786e6"
    },
    "target_source": {
      "git": "https://github.com/esp-mosaico/esp-mosaico-bsp.git",
      "path": "components/esp-mosaico-bsp",
      "type": "git"
    },
    "target_revision": "91e5e0b1aeb49d59697bb2db0f243d3463a786e6",
    "component_hash": "4d554ce060e9f4b048528a7b8ea808ef09a4a0df83b7357ec799dddb92d58ba9",
    "before_owner_sha256": "1bce508918a5693ec880f6917bb1bc85aa3eae9743b1275b15128e0ae46b2e7b",
    "before_target_sha256": "ea83395cf3c437e5e868e3a83ab925b544a4cfa2a1e46b1c86de3f9f0756d6a0",
    "before_declaration": {
      "version": "^0.2",
      "public": true,
      "override_path": "../esp-mosaico-bsp"
    },
    "after_owner_sha256": "1bce508918a5693ec880f6917bb1bc85aa3eae9743b1275b15128e0ae46b2e7b",
    "after_target_sha256": "f2e22a226336068fed82bcff968f9ec515e15a5a052351f13c09c025dfb72980",
    "after_declaration": {
      "version": "^0.2",
      "public": true,
      "override_path": "../esp-mosaico-bsp"
    },
    "target_version": "0.2.0"
  }
]''')


def prove_git_constraint(spec, old, references, description, old_root, new_root):
    """Bind an original local declaration to a locked Git source and CMake root."""
    owner, name = spec['owner'], spec['target']
    if owner not in references or name not in references:
        raise ValueError('Git constraint owner/target missing')
    owner_ref, target = references[owner], references[name]
    locked = [e for e in old['dependencies'][owner].get('dependencies', [])
              if edge_identity(e['name'], references, []) == name]
    if locked != [spec['locked_edge']]:
        raise ValueError('Git constraint locked edge differs')
    node = old['dependencies'][name]
    if (target['provenance'] != node or node['source'] != spec['target_source']
            or node['version'] != spec['target_revision']
            or node.get('component_hash') != spec['component_hash']):
        raise ValueError('Git constraint target provenance differs')
    edge = spec['locked_edge']
    if (node['source']['type'] != 'git' or edge['git'] != node['source']['git']
            or edge['version'] != node['version'] or edge['path'] != node['source']['path']
            or set(edge) & {'override_path', 'registry_url', 'service_url'}):
        raise ValueError('Git constraint source/revision differs')
    paths, declarations = {}, {}
    for side, root in (('before', old_root), ('after', new_root)):
        for role, ref in (('owner', owner_ref), ('target', target)):
            path = checked_path(ref[side], root)
            expected = checked_path(Path(root) / spec[side + '_' + role], root)
            if path != expected or not path.samefile(expected):
                raise ValueError('Git constraint owner/target root differs')
            if inventory(path) != ref['files_' + side]:
                raise ValueError('Git constraint complete content differs')
            manifest = checked_path(path / 'idf_component.yml', root)
            if sha(manifest) != spec[side + '_' + role + '_sha256']:
                raise ValueError('Git constraint manifest hash differs')
            paths[(side, role)] = path
        data = yaml.safe_load((paths[(side, 'owner')] / 'idf_component.yml').read_text())
        raw = [e for e in manifest_edges(data) if edge_identity(e['name'], references, []) == name]
        declaration = dict(name=name, **spec[side + '_declaration'])
        if raw != [declaration]:
            raise ValueError('Git constraint original/candidate declaration differs')
        if set(declaration) & {'git', 'registry_url', 'service_url'}:
            raise ValueError('Git constraint conflicting declaration selector')
        selectors = [k for k in ('path', 'override_path') if k in declaration]
        if len(selectors) != 1:
            raise ValueError('Git constraint requires exactly one local selector')
        destination = paths[(side, 'owner')] / declaration[selectors[0]]
        if side == 'before' and spec.get('missing_before_selector'):
            absent = Path(root) / spec['missing_before_selector']
            if (destination.resolve() != absent.resolve() or absent.exists() or absent.is_symlink()
                    or not absent.parent.resolve().is_relative_to(Path(root).resolve())):
                raise ValueError('Git constraint historical missing sibling differs')
        else:
            destination = checked_path(destination, root)
            if destination != paths[(side, 'target')] or not destination.samefile(paths[(side, 'target')]):
                raise ValueError('Git constraint selector targets different source')
        target_data = yaml.safe_load((paths[(side, 'target')] / 'idf_component.yml').read_text())
        version = target_data.get('version')
        if version != spec['target_version'] or not match(declaration['version'], version):
            raise ValueError('Git constraint target semver does not satisfy declaration')
        declarations[side] = previous.plain_edge_shape(declaration, name)
    if declarations['before'] != declarations['after']:
        raise ValueError('Git constraint original/candidate semantics differ')
    locked_shape = previous.plain_edge_shape(edge, name)
    locked_shape['version'] = declarations['before']['version']
    if locked_shape != declarations['before']:
        raise ValueError('Git constraint visibility/conditions differ from lock')
    cmake_evidence = {}
    for role, component in (('owner', owner), ('target', name)):
        key = component.replace('/', '__')
        cmake = description['build_component_info'].get(key)
        if cmake is None:
            raise ValueError('Git constraint effective CMake node missing')
        path = checked_path(cmake['dir'], old_root)
        if path != paths[('before', role)] or not path.samefile(paths[('before', role)]):
            raise ValueError('Git constraint effective CMake root differs')
        for field, value in (('alias', 'idf::' + key), ('target', '___idf_' + key),
                             ('prefix', 'idf'), ('type', 'LIBRARY'), ('lib', '__idf_' + key)):
            if cmake.get(field) != value:
                raise ValueError('Git constraint effective CMake identity differs')
        cmake_evidence[role] = copy.deepcopy(cmake)
    return dict(owner=owner, target=name, before_owner=str(paths[('before', 'owner')]),
        after_owner=str(paths[('after', 'owner')]), locked_edge=copy.deepcopy(edge),
        original_node=copy.deepcopy(node), expected_shape=declarations['before'],
        effective_cmake=cmake_evidence, spec=copy.deepcopy(spec))


def edges(raw, owner, references, aliases, root, original=False, history=(),
          root_overrides=(), git_constraints=()):
    result = previous.edges(raw, owner, references, aliases, root, original,
                            history, root_overrides)
    for edge in raw:
        if not original or not edge.get('git'):
            continue
        name = edge_identity(edge['name'], references, aliases)
        proofs = [p for p in git_constraints
                  if p['before_owner'] == str(owner) and p['target'] == name]
        if len(proofs) > 1:
            raise ValueError('duplicate Git constraint proof')
        if proofs:
            proof = proofs[0]
            if edge != proof['locked_edge'] or references[name]['provenance'] != proof['original_node']:
                raise ValueError('Git constraint proof edge/provenance differs')
            shape = dict(result[name], version=proof['expected_shape']['version'])
            if shape != proof['expected_shape']:
                raise ValueError('Git constraint proof visibility/conditions differs')
            result[name] = shape
        elif (references[name]['provenance']['source']['type'] == 'git'):
            # Only a literal original Git declaration may retain the Git-local
            # wildcard representation; a local semver declaration needs proof.
            path = checked_path(Path(owner) / 'idf_component.yml', root)
            declarations = [e for e in manifest_edges(yaml.safe_load(path.read_text()))
                            if edge_identity(e['name'], references, aliases) == name]
            if declarations != [edge]:
                raise ValueError('Git constraint missing exact local-semver proof')
    return result


def verify_frozen_inputs(contract):
    if contract.get('graph_revision') != 4:
        raise ValueError('unexpected V4 strict graph contract')
    previous.verify_frozen_inputs(contract)
    old = yaml.safe_load((Path(contract['old_root']) / 'dependencies.lock').read_text())
    proofs = [prove_git_constraint(spec, old, contract['references'], contract['old_description'],
                                  contract['old_root'], contract['new_root'])
              for spec in GIT_CONSTRAINTS]
    if proofs != contract.get('git_constraint_proofs'):
        raise ValueError('Git constraint frozen proofs differ')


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
                               root_overrides=root_overrides)
        try:
            original_edges = edges(before.get('dependencies', []), ref['before'], references, aliases,
                                   old_root, original=True, history=history, git_constraints=git_constraints)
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
    frozen = dict(schema=3, graph_revision=4, git_constraint_proofs=git_constraints, root_override_proofs=root_overrides, historical_substitutions=history, stage='prepared_graph_contract_not_solved', workspace=str(preparation.BUILDS.parents[2]),
        old_root=str(old_root), new_root=str(source), aliases=aliases, references=references,
        expected_nodes=expected, direct=sorted(old['direct_dependencies']),
        target=old['target'], lock_version=old['version'], pins=pins,
        old_description=old_description,
        strict_graph_accepted=False, deployment_ready=False)
    verify_frozen_inputs(frozen)
    return frozen



def verify_solution(contract_path, expected_contract_sha256):
    """Require BOTH real official outputs, retaining all V3 graph checks."""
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

