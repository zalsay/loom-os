"""V3: exact root override inheritance; no unproven source-selector omission.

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



# One reviewed historical substitution, not a general Git-to-local policy.
HISTORY = dict(
    owner='esp-mosaico-bsp', target='mosaico_boot_splash',
    owner_before='managed_components/esp-mosaico-bsp',
    owner_after='vendor/loom_frozen_components/esp-mosaico-bsp',
    target_relative='components/mosaico_boot_splash',
    locked_edge=dict(name='mosaico_boot_splash',
        git='https://github.com/esp-mosaico/esp-mosaico-bsp.git',
        path='components/mosaico_boot_splash',
        version='91e5e0b1aeb49d59697bb2db0f243d3463a786e6'),
    selected_node=dict(dependencies=[], source=dict(type='local',
        path='components/mosaico_boot_splash'), version='*'),
    before_manifest_sha256='ea83395cf3c437e5e868e3a83ab925b544a4cfa2a1e46b1c86de3f9f0756d6a0',
    after_manifest_sha256='f2e22a226336068fed82bcff968f9ec515e15a5a052351f13c09c025dfb72980',
    before_declaration=dict(version='*', override_path='../mosaico_boot_splash'),
    after_declaration=dict(version='*', override_path='../../../components/mosaico_boot_splash'),
    target_files={
    "CMakeLists.txt": "39cda0e67f869eda4e10371bf38e4c6542fbb3c953031d907937e1b7561e2dfe",
    "README.md": "9ddb5ac82e5115d20cc51342646a9c7caeee5855082d65461f1f4d5414b28214",
    "tools/generate_boot_logo.py": "f529215ed9a9b5fe8dadf25cf51d3b15a18e54909d5aa36807171483aa93b3fc",
    "app/mosaic_boot_splash.c": "119f35bbfe60f648acbb4dfcc4a4dab7055b0b6a25ea5e757392fdb04f21e54c",
    "include/mosaic_boot_splash.h": "7c46dbd4617dd551740f45b8e6d1a3c9a87f2d6d5d54835b5f180d6a0c6f48c1",
    "include/mosaic_boot_logo.h": "17892071fa1cbf1fb2e3c493adc696a9ed78a746a5326c7fcecf2da3bc813d80",
    "include/mosaico_boot_handoff.h": "c88004f183da3a0fc3709e4c26f54195ec3fb2a94cca8326b67bdeaab9dfb087",
    "bootloader/mosaico_boot_splash.c": "5e325de4e4fa336206308e5e8aa8d6e98cc08d3a54977f5e41ca439d0890e2a5",
    "assets/mosaic_boot_logo.png": "8aadab93c5652ff46d649b9c6de3b7033888b48c1d6079476872a55f71f819c3"
}
)


def prove_history(spec, old, references, description, old_root, new_root):
    """Prove ONE owner/edge against complete hash-bound historical evidence."""
    owner, name = spec['owner'], spec['target']
    if owner not in references or name not in references:
        raise ValueError('historical owner/target missing')
    owner_ref, target_ref = references[owner], references[name]
    paths = {}
    for side, root in (('before', old_root), ('after', new_root)):
        for role, ref, relative in (
                ('owner', owner_ref, spec['owner_' + side]),
                ('target', target_ref, spec['target_relative'])):
            actual = checked_path(ref[side], root)
            expected = checked_path(Path(root) / relative, root)
            if actual != expected or not actual.samefile(expected):
                raise ValueError('historical owner/target root differs')
            paths[(role, side)] = actual
    declared = [e for e in old['dependencies'][owner].get('dependencies', [])
                if e.get('name') == name]
    if declared != [spec['locked_edge']]:
        raise ValueError('historical locked edge differs')
    if (old['dependencies'][name] != spec['selected_node']
            or target_ref['provenance'] != spec['selected_node']):
        raise ValueError('historical selected local node differs')
    for side in ('before', 'after'):
        manifest = checked_path(paths[('owner', side)] / 'idf_component.yml',
                                old_root if side == 'before' else new_root)
        if sha(manifest) != spec[side + '_manifest_sha256']:
            raise ValueError('historical owner manifest hash differs')
        declaration = yaml.safe_load(manifest.read_text())['dependencies'][name]
        if declaration != spec[side + '_declaration']:
            raise ValueError('historical owner declaration differs')
        directory = paths[('target', side)]
        if (inventory(directory) != spec['target_files']
                or target_ref['files_' + side] != spec['target_files']):
            raise ValueError('historical complete local content differs')
        if (directory / 'idf_component.yml').exists():
            raise ValueError('historical CMake-only target acquired a manifest')
    cmake = description['build_component_info'][name]
    actual = checked_path(cmake['dir'], old_root)
    if actual != paths[('target', 'before')] or not actual.samefile(paths[('target', 'before')]):
        raise ValueError('historical effective CMake root differs')
    if (cmake['alias'] != 'idf::' + name or cmake['target'] != '___idf_' + name
            or cmake['prefix'] != 'idf' or cmake['type'] != 'LIBRARY'
            or cmake['lib'] != '__idf_' + name):
        raise ValueError('historical effective CMake identity differs')
    candidate = spec['after_declaration']
    destination = checked_path(paths[('owner', 'after')] / candidate['override_path'], new_root)
    if destination != paths[('target', 'after')] or not destination.samefile(paths[('target', 'after')]):
        raise ValueError('historical replacement selector differs')
    return dict(owner=owner, target=name, before_owner=str(paths[('owner', 'before')]),
        after_owner=str(paths[('owner', 'after')]), locked_edge=copy.deepcopy(spec['locked_edge']),
        selected_node=copy.deepcopy(spec['selected_node']),
        before_manifest_sha256=spec['before_manifest_sha256'],
        after_manifest_sha256=spec['after_manifest_sha256'],
        target_files=copy.deepcopy(spec['target_files']), effective_cmake=copy.deepcopy(cmake),
        original_root=str(paths[('target', 'before')]), replacement_root=str(paths[('target', 'after')]),
        replacement_declaration=copy.deepcopy(candidate))


def proven_git_edge(edge, owner, target, history):
    for proof in history:
        if (str(owner) == proof['before_owner'] and edge.get('name') == proof['target']):
            if edge != proof['locked_edge'] or target['provenance'] != proof['selected_node']:
                raise ValueError('historical Git edge or selected node differs')
            return True
    return False



# Snapshot-specific root override: three reviewed incoming declarations only.
ROOT_OVERRIDE = {'target': 'espressif/esp_video',
 'target_relative': 'third-party/esp-claw/components/common/esp_video',
 'main_relative': 'main/idf_component.yml',
 'main_before_sha256': '614c845d52ba760531cbdb270d1d02e622e3dcba414041ef98e25fcd0ff6dba0',
 'main_after_sha256': '54ebf78084adf2e990bb22487b395316cbbf925ff5ed9b68deddf6986a869f31',
 'root_overrides': [{'espressif/esp_video': {'with': {'espressif/esp_video': {'path': '../third-party/esp-claw/components/common/esp_video'}},
                                             'reason': 'Retain the exact historical project-local '
                                                       'esp_video wrapper to claw_video; not '
                                                       'registry esp_video'}}],
 'target_node': {'component_hash': 'ef614cc04e69e117fd08272a8b347ae5972eff2d0c8659af6444f8484931c7c1',
                 'dependencies': [{'name': 'espressif/cmake_utilities',
                                   'registry_url': 'https://components.espressif.com',
                                   'require': 'private',
                                   'version': '0.*'},
                                  {'name': 'espressif/esp_cam_sensor',
                                   'registry_url': 'https://components.espressif.com',
                                   'require': 'private',
                                   'version': '2.4.*'},
                                  {'name': 'espressif/esp_h264',
                                   'registry_url': 'https://components.espressif.com',
                                   'require': 'private',
                                   'rules': [{'if': 'target in [esp32p4]'}],
                                   'version': '1.3.*'},
                                  {'name': 'espressif/esp_ipa',
                                   'registry_url': 'https://components.espressif.com',
                                   'require': 'private',
                                   'rules': [{'if': 'target in [esp32p4]'}],
                                   'version': '2.3.*'},
                                  {'name': 'idf', 'require': 'private', 'version': '>=5.4'},
                                  {'name': 'espressif/usb_host_uvc',
                                   'registry_url': 'https://components.espressif.com',
                                   'require': 'private',
                                   'rules': [{'if': 'target in [esp32p4, esp32s3, esp32s31]'}],
                                   'version': '2.5.*'}],
                 'source': {'registry_url': 'https://components.espressif.com/', 'type': 'service'},
                 'targets': ['esp32p4',
                             'esp32s3',
                             'esp32c3',
                             'esp32c5',
                             'esp32c6',
                             'esp32c61',
                             'esp32s31'],
                 'version': '2.4.1'},
 'cmake_name': 'esp_video',
 'cmake_node': {'alias': 'idf::esp_video',
                'target': '___idf_esp_video',
                'prefix': 'idf',
                'type': 'CONFIG_ONLY',
                'lib': '__idf_esp_video',
                'reqs': ['tda-2030__claw_video'],
                'priv_reqs': [],
                'managed_reqs': ['tda-2030__claw_video'],
                'managed_priv_reqs': [],
                'file': '',
                'sources': [],
                'include_dirs': []},
 'owners': {'espressif/esp_board_manager': {'before_relative': 'managed_components/espressif__esp_board_manager',
                                            'after_relative': 'vendor/loom_frozen_components/espressif__esp_board_manager',
                                            'before_sha256': 'e69aa1c45f5706c3e3867d5893caf025bb0a91a533107931579564cec260e0ae',
                                            'after_sha256': '5a0d1b26b33cd41b1b2fc28a86b9fd2f4b8d0c621aa2efd3b9a4ff59cd60af47',
                                            'before': {'matches': [{'if': '$CONFIG{ESP_BOARD_DEV_CAMERA_SUPPORT} '
                                                                          '== True'}],
                                                       'require': 'public',
                                                       'version': '^2.1.0'},
                                            'after': {'matches': [{'if': '$CONFIG{ESP_BOARD_DEV_CAMERA_SUPPORT} '
                                                                         '== True'}],
                                                      'require': 'private',
                                                      'version': '^2.1.0'},
                                            'locked_edge': {'matches': [{'if': '$CONFIG{ESP_BOARD_DEV_CAMERA_SUPPORT} '
                                                                               '== True'}],
                                                            'name': 'espressif/esp_video',
                                                            'registry_url': 'https://components.espressif.com',
                                                            'require': 'private',
                                                            'version': '^2.1.0'}},
            'mosaico_module_camera': {'before_relative': 'managed_components/mosaico_module_camera',
                                      'after_relative': 'vendor/loom_frozen_components/mosaico_module_camera',
                                      'before_sha256': '2e883ddf3d981a769d84e49dfcd620dc0ffc8d6232658d82493d3e75acf5a9f1',
                                      'after_sha256': '2e883ddf3d981a769d84e49dfcd620dc0ffc8d6232658d82493d3e75acf5a9f1',
                                      'before': {'version': '^2.4.1', 'public': True},
                                      'after': {'version': '^2.4.1', 'public': True},
                                      'locked_edge': {'name': 'espressif/esp_video',
                                                      'public': True,
                                                      'version': '^2.4.1'}},
            'lua_module_camera': {'before_relative': 'third-party/esp-claw/components/lua_modules/lua_module_camera',
                                  'after_relative': 'third-party/esp-claw/components/lua_modules/lua_module_camera',
                                  'before_sha256': 'abffe006f3b9f2b049a24c3f5ac5359382fb6e35df13b94e1740f26d45717d90',
                                  'after_sha256': '2b6e62730ed7b6f222eed94d5f2e1baf7b47b008b87fb7ffa4da19844a4e3628',
                                  'before': '^2.0.1',
                                  'after': '^2.0.1',
                                  'locked_edge': {'name': 'espressif/esp_video',
                                                  'version': '^2.0.1'}}},
 'target_files_before': {'CMakeLists.txt': '1b07b2a81841a6e12fc589126fca551dfa39cd6db0646f802740972b48a2cf1b',
                         'idf_component.yml': 'b3a2b355c12c5be7dbf3cceb7b2ffb99faca72c70f9d53d71add178544f07339'},
 'target_files_after': {'CMakeLists.txt': '1b07b2a81841a6e12fc589126fca551dfa39cd6db0646f802740972b48a2cf1b',
                        'idf_component.yml': '1aa8b5799942dd79661994eef54ea9e9591a0b7eea877ef20ae0ec4b3db59295'}}


def plain_edge_shape(edge, name):
    return dict(name=name, version=edge.get('version', '*'), require=visibility(edge),
                rules=copy.deepcopy(edge.get('rules', [])), matches=copy.deepcopy(edge.get('matches', [])))


def prove_root_override(spec, old, references, description, old_root, new_root):
    """Bind root override, original declarations, API-bound declarations and source."""
    target_name = spec['target']
    if target_name not in references:
        raise ValueError('root override target missing')
    target = references[target_name]
    if old['dependencies'][target_name] != spec['target_node'] or target['provenance'] != spec['target_node']:
        raise ValueError('root override original node provenance differs')
    mains, target_paths = {}, {}
    for side, root in (('before', old_root), ('after', new_root)):
        main = checked_path(Path(root) / spec['main_relative'], root)
        mains[side] = main
        if sha(main) != spec['main_' + side + '_sha256']:
            raise ValueError('root override main manifest hash differs')
        data = yaml.safe_load(main.read_text())
        if side == 'before':
            if data.get('overrides'):
                raise ValueError('unreviewed original root overrides')
        elif data.get('overrides') != spec['root_overrides']:
            raise ValueError('root override replacement declaration differs')
        actual = checked_path(target[side], root)
        expected = checked_path(Path(root) / spec['target_relative'], root)
        if actual != expected or not actual.samefile(expected):
            raise ValueError('root override target path differs')
        if (inventory(actual) != spec['target_files_' + side]
                or target['files_' + side] != spec['target_files_' + side]):
            raise ValueError('root override complete wrapper content differs')
        target_paths[side] = actual
    override = spec['root_overrides'][0][target_name]['with'][target_name]
    if set(override) != {'path'}:
        raise ValueError('root override cannot invent version/visibility/conditions')
    chosen = checked_path(mains['after'].parent / override['path'], new_root)
    if chosen != target_paths['after'] or not chosen.samefile(target_paths['after']):
        raise ValueError('root override replacement selector differs')
    cmake = description['build_component_info'][spec['cmake_name']]
    actual = checked_path(cmake['dir'], old_root)
    if actual != target_paths['before'] or not actual.samefile(target_paths['before']):
        raise ValueError('root override historical CMake root differs')
    if {k: v for k, v in cmake.items() if k != 'dir'} != spec['cmake_node']:
        raise ValueError('root override historical CMake node differs')
    # Project-local precedence must not silently shadow the chosen replacement.
    for name, ref in references.items():
        if name != target_name and name.rsplit('/', 1)[-1] == target_name.rsplit('/', 1)[-1]:
            raise ValueError('root override local precedence identity collision')
    owners, declared = {}, set()
    paths = {mains['after']}
    for name, ref in references.items():
        path = Path(ref['after']) / 'idf_component.yml'
        if not path.exists():
            continue
        paths.add(checked_path(path, new_root))
        data = yaml.safe_load(path.read_text())
        for raw_name in data.get('dependencies', {}):
            if edge_identity(raw_name, references, []) == target_name:
                declared.add((name, raw_name))
    if declared != {(owner, target_name) for owner in spec['owners']}:
        raise ValueError('root override incoming owner/edge inventory differs')
    for path in paths:
        if path != mains['after'] and yaml.safe_load(path.read_text()).get('overrides'):
            raise ValueError('root override defined in another manifest')
    for owner, record in spec['owners'].items():
        if owner not in references:
            raise ValueError('root override incoming owner missing')
        ref = references[owner]
        for side, root in (('before', old_root), ('after', new_root)):
            actual = checked_path(ref[side], root)
            expected = checked_path(Path(root) / record[side + '_relative'], root)
            if actual != expected or not actual.samefile(expected):
                raise ValueError('root override incoming owner path differs')
            path = checked_path(actual / 'idf_component.yml', root)
            if sha(path) != record[side + '_sha256']:
                raise ValueError('root override incoming manifest hash differs')
            if yaml.safe_load(path.read_text())['dependencies'][target_name] != record[side]:
                raise ValueError('root override incoming declaration differs')
        locked = [e for e in old['dependencies'][owner].get('dependencies', [])
                  if edge_identity(e['name'], references, []) == target_name]
        if locked != [record['locked_edge']]:
            raise ValueError('root override original locked edge differs')
        candidate = dict(name=target_name, **({'version': record['after']} if isinstance(record['after'], str)
                                            else record['after']))
        original_shape = edges(locked, ref['before'], references, [], old_root, original=True)[target_name]
        if plain_edge_shape(candidate, target_name) != original_shape:
            raise ValueError('root override original semantics differs')
        owners[owner] = dict(before_owner=ref['before'], after_owner=ref['after'],
            expected_shape=original_shape, locked_edge=copy.deepcopy(record['locked_edge']),
            before_manifest_sha256=record['before_sha256'], after_manifest_sha256=record['after_sha256'])
    return dict(target=target_name, original_root=str(target_paths['before']),
        replacement_root=str(target_paths['after']), target_files=copy.deepcopy(spec['target_files_after']),
        original_node=copy.deepcopy(spec['target_node']), root_manifest=str(mains['after']),
        before_main_manifest=str(mains['before']), main_before_sha256=spec['main_before_sha256'],
        main_after_sha256=spec['main_after_sha256'], root_overrides=copy.deepcopy(spec['root_overrides']),
        effective_cmake=copy.deepcopy(cmake), owners=owners)


def proven_root_edge(edge, owner, target, root, root_overrides):
    for proof in root_overrides:
        if edge.get('name') != proof['target']:
            continue
        for record in proof['owners'].values():
            if str(owner) != record['after_owner']:
                continue
            if set(edge) & {'path', 'override_path', 'git', 'registry_url', 'service_url'}:
                raise ValueError('root override inherited edge gained conflicting selector')
            if plain_edge_shape(edge, proof['target']) != record['expected_shape']:
                raise ValueError('root override inherited edge semantics differs')
            selected = checked_path(target['after'], root)
            if (selected != Path(proof['replacement_root']) or not selected.samefile(proof['replacement_root'])
                    or target['provenance'] != proof['original_node']
                    or inventory(selected) != proof['target_files']):
                raise ValueError('root override inherited source proof differs')
            path = checked_path(proof['root_manifest'], root)
            if sha(path) != proof['main_after_sha256']:
                raise ValueError('root override inherited main hash differs')
            return True
    return False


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


def edges(raw, owner, references, aliases, root, original=False, history=(), root_overrides=()):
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
            if source.get('type') == 'local':
                if not proven_git_edge(edge, owner, target, history):
                    raise ValueError('git-to-local substitution lacks exact historical edge proof')
            elif (source.get('type') != 'git' or edge['git'] != source.get('git')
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
            if (not original and target is not None and not selectors
                    and not proven_root_edge(edge, owner, target, root, root_overrides)):
                raise ValueError('frozen local dependency source selector omitted')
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
    if contract.get('schema') != 3 or contract.get('stage') != 'prepared_graph_contract_not_solved':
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
    description = old_root / 'build/project_description.json'
    old_description = json.loads(description.read_text())
    history = [prove_history(HISTORY, old, references, old_description, old_root, source)]
    root_overrides = [prove_root_override(ROOT_OVERRIDE, old, references, old_description, old_root, source)]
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
                                   old_root, original=True, history=history)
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
    frozen = dict(schema=3, root_override_proofs=root_overrides, historical_substitutions=history, stage='prepared_graph_contract_not_solved', workspace=str(preparation.BUILDS.parents[2]),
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
                               root_overrides=contract.get('root_override_proofs', ())))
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


