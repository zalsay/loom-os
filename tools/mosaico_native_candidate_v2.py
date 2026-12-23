"""V2 native-visibility derivation with exact inherited video proof; immutable ancestors are never rewritten.

The 267 audit authorizes only its eleven frozen manifests and 32 visibility
conflicts. API identity/constraints/conditions remain checked. A new receipt
and derived comparison contract retain native semantics, not the API rewrite.
This module never configures/builds or accepts a graph.
"""
import copy
import json
from pathlib import Path
import shutil

import yaml
from idf_component_tools.manager import ManifestManager
from tools import mosaico_graph_relocation_v2 as relocation
from tools import mosaico_manifest_semantics as semantic
from tools import mosaico_dependency_contract as api
from tools import mosaico_local_dependencies_v7 as preparation

graph = relocation.graph
AUDIT = relocation.ARCHIVES / '2026-11-03-ep04-manifest-semantics-267/SEMANTIC.AUDIT.json'
AUDIT_SHA = 'cbf0713ebaedd05cc8879b9a1eab6bdb36d9675505debb59f00265376abed981'
OWNERS = tuple('espressif/' + name for name in (
    'esp_asrc', 'esp_audio_effects', 'esp_audio_render', 'esp_board_manager',
    'esp_bt_audio', 'esp_player', 'esp_video_render', 'gmf_audio', 'gmf_io',
    'gmf_video', 'spi_nand_flash'))
ROOTS = ('asr_service', 'esp_lvgl_present', 'mosaico_camera_service')
RECEIPT = 'NATIVE.CANDIDATE.V2.json'


def checked_json(path, digest):
    path = relocation.safe_path(path)
    if not path.is_file() or graph.sha(path) != digest:
        raise ValueError('native policy input digest differs')
    return json.loads(path.read_text())


def policy_rows(audit):
    rows = audit.get('components', [])
    if (audit.get('status') != 'semantic_audit_complete_not_built'
            or audit.get('strict_graph_accepted') is not False
            or audit.get('deployment_ready') is not False
            or audit.get('conflicted_components') != list(OWNERS)
            or [r['identity'] for r in rows] != list(OWNERS)
            or sum(len(r['report']['conflicts']) for r in rows) != 32):
        raise ValueError('exact eleven-owner/32-edge native policy required')
    for row in rows:
        conflicts = row['report']['conflicts']
        if (not conflicts or len({r['name'] for r in conflicts}) != len(conflicts)
                or any((r['native'], r['api']) != ('public', 'private') for r in conflicts)):
            raise ValueError('unreviewed native/API conflict')
    return {r['identity']: r for r in rows}


def preserve_native(original, metadata, expected_report):
    report = semantic.audit_manifest(original, metadata)
    if report != expected_report:
        raise ValueError('native/API policy drift')
    return copy.deepcopy(original)


def semantic_delta(before, after, report):
    """Only the explicitly audited private->public edges may change."""
    if set(before) != set(after):
        raise ValueError('native dependency inventory differs')
    expected = {r['name']: r for r in report['conflicts']}
    changed = set()
    for name in before:
        a, b = copy.deepcopy(before[name]), copy.deepcopy(after[name])
        left, right = a.pop('require'), b.pop('require')
        if a != b:
            raise ValueError('native nonvisibility semantics differ')
        if left != right:
            row = expected.get(name)
            if not row or (left, right) != (row['api'], row['native']):
                raise ValueError('unreviewed native semantic change')
            changed.add(name)
    if changed != set(expected):
        raise ValueError('native conflict coverage differs')


def native_override_proofs(parent, plans):
    """Carry a frozen video source proof, changing ONLY an audited edge shape.

    Source identity/inventory, main override and original provenance stay exact.
    Native/public semantics cannot borrow a private/API owner shape unchanged.
    """
    from tools.mosaico_strict_graph_v3 import plain_edge_shape
    result = copy.deepcopy(parent['root_override_proofs'])
    for proof in result:
        if proof['target'] != preparation.reviewed.VIDEO:
            raise ValueError('unreviewed root override target')
        for name, owner in proof['owners'].items():
            plan = plans.get(name)
            if plan is None:
                continue
            ref = parent['references'][name]
            if (owner['after_owner'] != ref['after']
                    or owner['after_manifest_sha256'] != plan['before']):
                raise ValueError('native override owner/manifest provenance differs')
            raw = [e for e in graph.manifest_edges(plan['data']) if e['name'] == proof['target']]
            if len(raw) != 1:
                raise ValueError('native override incoming edge inventory differs')
            if set(raw[0]) & {'path','override_path','git','registry_url','service_url'}:
                raise ValueError('native override inherited edge gained selector')
            after = plain_edge_shape(raw[0], proof['target'])
            before = owner['expected_shape']
            conflicts = [r for r in plan['report']['conflicts'] if r['name'] == proof['target']]
            semantic_delta({proof['target']:before}, {proof['target']:after}, {'conflicts':conflicts})
            owner['expected_shape'] = after
            owner['after_manifest_sha256'] = plan['after']
    return result


def derive_view(parent, origin, destination, files, plans):
    if set(plans) != set(OWNERS):
        raise ValueError('native plans incomplete')
    proved_parent = copy.deepcopy(parent)
    proved_parent['root_override_proofs'] = native_override_proofs(parent, plans)
    view = relocation.comparison_view(proved_parent, origin, destination, files)
    for name, plan in plans.items():
        # The planned destinations do not exist yet. Relative selectors are
        # identical within a copy: prove them against the immutable origin.
        ref = parent['references'][name]
        raw = graph.manifest_edges(plan['data'])
        new_edges = graph.edges(raw, ref['after'], parent['references'], parent['aliases'], origin,
                                root_overrides=proved_parent['root_override_proofs'])
        old_edges = view['expected_nodes'][name]['dependencies']
        semantic_delta(old_edges, new_edges, plan['report'])
        view['expected_nodes'][name]['dependencies'] = new_edges
    view.update(graph_revision=10, stage='native_comparison_contract_not_configured',
                native_policy_sha256=AUDIT_SHA, strict_graph_accepted=False, deployment_ready=False)
    return view


def plan_source(parent, destination, audit):
    rows = policy_rows(audit)
    origin = Path(parent['new_root'])
    native = Path(parent['old_root'])
    receipt = json.loads((origin.parent/'LOCAL.DEPENDENCIES.json').read_text())
    locked = yaml.safe_load((native/'dependencies.lock').read_text())
    metadata = api.load_metadata(receipt['metadata_index'], receipt['metadata_index_sha256'], locked)
    if set(metadata) != set(OWNERS):
        raise ValueError('metadata owner inventory differs')
    qualified = {name: api.verified_target(name, parent['references'][name]['before'], native,
        parent['references'][name]['files_before'], parent['references'][name]['provenance'])
        for name in preparation.ALIASES}
    targets = {api.canonical(n): destination/Path(r['after']).relative_to(origin)
               for n, r in parent['references'].items()}
    old_targets = {n: origin/p.relative_to(destination) for n, p in targets.items()}
    plans = {}
    for name in OWNERS:
        ref, row = parent['references'][name], rows[name]
        before = Path(ref['before'])/'idf_component.yml'
        current = Path(ref['after'])/'idf_component.yml'
        if (graph.sha(before) != row['original_manifest_sha256']
                or graph.sha(current) != row['candidate_manifest_sha256']
                or metadata[name]['body_sha256'] != row['raw_api_sha256']):
            raise ValueError('native manifest/API provenance differs')
        original = yaml.safe_load(before.read_text())
        data = preserve_native(original, metadata[name], row['report'])
        prior = preparation.candidate_manifest(original, metadata[name], current.parent, old_targets, qualified)
        if yaml.safe_load(current.read_text()) != prior:
            raise ValueError('frozen API preparation no longer reproduced')
        relative = current.relative_to(origin).as_posix()
        folder = destination/Path(relative).parent
        qualified_data = api.qualify_frozen_names(data, qualified)
        result = preparation.previous.redirect_manifest(qualified_data, folder, targets)
        if preparation.previous.semantic_manifest(qualified_data) != preparation.previous.semantic_manifest(result):
            raise ValueError('native relocation changed semantics')
        payload = yaml.safe_dump(result, sort_keys=False).encode()
        plans[name] = dict(relative=relative, before=graph.sha(current),
            after=relocation.digest_bytes(payload), data=result, report=row['report'],
            original_manifest_sha256=graph.sha(before), raw_api_sha256=row['raw_api_sha256'])
    return plans


def expected(parent, destination, audit):
    origin = Path(parent['new_root'])
    spec = relocation.prove_upstream_link(parent)
    tree = relocation.tree_inventory(origin, spec)
    plans = plan_source(parent, destination, audit)
    files = relocation.expected_files(tree['files'], origin, destination)
    for plan in plans.values():
        files[plan['relative']] = plan['after']
    view = derive_view(parent, origin, destination, files, plans)
    return spec, tree, plans, files, view


def prepare(destination):
    parent = relocation.load_parent(relocation.PARENT, relocation.PARENT_SHA)
    origin = Path(parent['new_root'])
    destination = relocation.destination_path(destination, origin)
    if destination.parent.exists() or destination.parent.is_symlink():
        raise ValueError('fresh destination required; no adoption/overwrite')
    audit = checked_json(AUDIT, AUDIT_SHA)
    spec, before, plans, files, view = expected(parent, destination, audit)
    # All policies/semantic deltas and sources are checked BEFORE first write.
    destination.parent.mkdir()
    shutil.copytree(origin, destination, symlinks=True,
                    ignore=shutil.ignore_patterns(*sorted(relocation.SKIP)))
    (destination/relocation.BOARD).write_bytes(relocation.board_text(origin, destination))
    for plan in plans.values():
        p = destination/plan['relative']
        if graph.sha(p) != plan['before']:
            raise ValueError('native planned manifest changed before write')
        p.write_text(yaml.safe_dump(plan['data'], sort_keys=False))
        ManifestManager(p.parent, p.parent.name).load()
    actual = relocation.tree_inventory(destination, spec)
    if actual != dict(files=files, links=before['links']):
        raise ValueError('native complete destination tree differs')
    if any((origin/n).samefile(destination/n) for n in files):
        raise ValueError('native source copy shares inode')
    if relocation.tree_inventory(origin, spec) != before:
        raise ValueError('native immutable origin changed')
    report = dict(schema=2, stage='native_candidate_prepared_not_configured',
        parent_contract=str(relocation.PARENT), parent_contract_sha256=relocation.PARENT_SHA,
        audit_path=str(AUDIT), audit_sha256=AUDIT_SHA, origin=str(origin), destination=str(destination),
        origin_tree=before, destination_tree=actual, native_plans=plans,
        comparison_contract=view, upstream_link_proof=spec,
        lock_unchanged=True, config_unchanged=True, strict_graph_accepted=False, deployment_ready=False)
    with (destination.parent/RECEIPT).open('x') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    return report


def verify(path, digest):
    """PRE-configure only. Re-derive, do not trust a self-asserted contract."""
    path = relocation.safe_path(path)
    value = checked_json(path, digest)
    if (path.name != RECEIPT or value.get('schema') != 2
            or value.get('stage') != 'native_candidate_prepared_not_configured'
            or value.get('strict_graph_accepted') is not False or value.get('deployment_ready') is not False
            or value.get('lock_unchanged') is not True or value.get('config_unchanged') is not True
            or value['parent_contract'] != str(relocation.PARENT)
            or value['parent_contract_sha256'] != relocation.PARENT_SHA
            or value['audit_path'] != str(AUDIT) or value['audit_sha256'] != AUDIT_SHA):
        raise ValueError('native preparation receipt state differs')
    parent = relocation.load_parent(relocation.PARENT, relocation.PARENT_SHA)
    origin = Path(parent['new_root'])
    destination = relocation.destination_path(value['destination'], origin)
    if value['origin'] != str(origin) or path.parent != destination.parent:
        raise ValueError('native receipt location differs')
    spec, before, plans, files, view = expected(parent, destination, checked_json(AUDIT, AUDIT_SHA))
    actual = relocation.tree_inventory(destination, spec)
    if (value['origin_tree'] != before or value['destination_tree'] != actual
            or actual != dict(files=files, links=before['links']) or value['native_plans'] != plans
            or value['comparison_contract'] != view or value['upstream_link_proof'] != spec
            or any((origin/n).samefile(destination/n) for n in files)):
        raise ValueError('native prepared source/contract differs')
    return dict(status='native_candidate_verified_not_configured', files=len(files),
                links=len(actual['links']), native_manifests=len(plans), visibility_edges=32,
                nodes=len(view['expected_nodes']), references=len(view['references']),
                lock_unchanged=True, config_unchanged=True,
                strict_graph_accepted=False, deployment_ready=False)


def root_serialization_view(contract, candidate, description):
    """Exact three-root serialization proof, never a blanket empty-lock waiver.

    A fresh candidate description and complete before/after source are required.
    Only the in-memory serialization view is supplemented; raw lock stays empty.
    Full lock AND all four CMake channels must still be compared by the caller.
    """
    view = copy.deepcopy(candidate)
    proofs = []
    references = contract['references']
    root = Path(contract['new_root'])
    for name in ROOTS:
        historical = [p for p in contract['declaration_proofs']
                      if p['owner'] == name and p['kind'] == 'omitted']
        if len(historical) != 1 or historical[0]['locked_raw'] != []:
            raise ValueError('exact historical omitted-root proof required')
        ref = references[name]
        for side in ('before', 'after'):
            source_root = contract['old_root'] if side == 'before' else root
            p = graph.checked_path(ref[side], source_root)
            if graph.inventory(p) != ref['files_'+side]:
                raise ValueError('root complete source differs')
        owner = Path(ref['after'])
        if (str(owner) != historical[0]['after_owner']
                or str(Path(ref['before'])) != historical[0]['before_owner']
                or ref['provenance'].get('dependencies') != []):
            raise ValueError('root provenance/owner differs')
        node = candidate['dependencies'].get(name)
        allowed = {'source', 'version', 'dependencies', 'targets'}
        if (not isinstance(node, dict) or set(node)-allowed
                or node.get('dependencies') != []
                or node['source'] != dict(type='local', path=owner.relative_to(root).as_posix())
                or candidate['direct_dependencies'].count(name) != 1
                or name not in contract['direct']):
            raise ValueError('root exact local empty-lock/direct record required')
        manifest = owner/'idf_component.yml'
        if (graph.sha(manifest) != historical[0]['candidate_manifest_sha256']
                or graph.sha(Path(ref['before'])/'idf_component.yml') != historical[0]['original_manifest_sha256']):
            raise ValueError('root manifest pin differs')
        raw = graph.manifest_edges(yaml.safe_load(manifest.read_text()))
        normalized = graph.edges(raw, owner, references, contract['aliases'], root)
        wanted = contract['expected_nodes'][name]
        if (normalized != historical[0]['normalized'] or normalized != wanted['dependencies']
                or node.get('version', '*') != wanted['version']
                or sorted(node.get('targets', [])) != wanted['targets']):
            raise ValueError('root version/targets/native edges differ')
        old = contract['old_description']['build_component_info'][name]
        info = description['build_component_info'].get(name)
        fields = ('reqs', 'priv_reqs', 'managed_reqs', 'managed_priv_reqs', 'alias', 'target')
        if (not info or graph.checked_path(info['dir'], root) != owner
                or any(info.get(k) != old.get(k) for k in fields)):
            raise ValueError('root effective CMake source/channels differ')
        for target in normalized:
            if target == 'idf':
                continue
            t = references[target]
            cmake = description['build_component_info'].get(target.replace('/', '__'))
            if (not cmake or graph.checked_path(cmake['dir'], root) != Path(t['after'])
                    or graph.inventory(t['after']) != t['files_after']
                    or target not in candidate['dependencies']):
                raise ValueError('root target source/CMake/node missing')
        view['dependencies'][name]['dependencies'] = raw
        proofs.append(dict(owner=name, source=str(owner), original_node=ref['provenance'],
                           raw_lock_node=copy.deepcopy(node), manifest_sha256=graph.sha(manifest),
                           normalized=normalized, cmake={k:info[k] for k in fields}))
    return view, proofs
