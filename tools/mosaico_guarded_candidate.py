"""Fresh native candidate with the reviewed source-bound build guard.

No configure, subprocess, build, download or device operation. Configuration
proof is rederived from immutable ancestors, never from a postconfigure tree.
"""
import copy
import json
import os
from pathlib import Path
import shutil

from idf_component_tools.manager import ManifestManager
from tools import mosaico_build_guard as guard
from tools import mosaico_native_config as previous

native = previous.native
relocation = native.relocation
envelope = previous.envelope
PROFILE = 'tools/cmake/legacy_layout.cmake'
PROFILE_SHA = '4139b3d19db09086f40dc885b308b8253ee41d24aaf9796fb9d0f16644434919'
HELPER_SHA = 'c86645cf403935f8573ea6bc37197f7aed7f4af1a123f0581fe42fa3559baa9f'
PROPOSED_SHA = '57e1fb704b575473d79e2e0fe95b8d2df64fda5de5af592e72658da9e5339630'
RECEIPT = 'GUARDED.CANDIDATE.json'
STAGE = 'guarded_native_candidate_prepared_not_configured'
ORDINARY = ('all', 'app', 'edge_agent.elf', 'loom_legacy_images', 'esp-idf/efuse/libefuse.a')
DENIED = ('flash', 'app-flash', 'encrypted-app-flash', 'encrypted-flash',
          'erase-flash', 'monitor', 'merge-bin', 'system-flash',
          'encrypted-system-flash', 'dfu-flash', 'efuse-common-table',
          'efuse_common_table', 'efuse-custom-table', 'efuse_custom_table',
          'show-efuse-table', 'show_efuse_table', 'efuse_test_table')


def profile_payload(original, helper):
    if envelope.digest(helper.encode()) != HELPER_SHA:
        raise ValueError('reviewed helper digest differs')
    payload = guard.guarded_profile(original, PROFILE_SHA, helper)
    if envelope.digest(payload.encode()) != PROPOSED_SHA:
        raise ValueError('reviewed proposed profile digest differs')
    return payload


def transformed_files(files, original, helper):
    if files.get(PROFILE) != PROFILE_SHA:
        raise ValueError('source profile identity differs')
    result = dict(files)
    result[PROFILE] = envelope.digest(profile_payload(original, helper).encode())
    return result


def directories(origin):
    result = []
    for folder, children, _ in os.walk(origin, followlinks=False):
        children[:] = [n for n in children if n not in relocation.SKIP]
        for name in children:
            p = Path(folder)/name
            if p.is_symlink():
                raise ValueError('unexpected source directory link')
            result.append(p.relative_to(origin).as_posix())
    return sorted(result)


def derive(destination):
    parent = relocation.load_parent(relocation.PARENT, relocation.PARENT_SHA)
    origin = Path(parent['new_root'])
    destination = relocation.destination_path(destination, origin)
    spec, before, plans, files, view = native.expected(parent, destination,
        native.checked_json(native.AUDIT, native.AUDIT_SHA))
    original = (origin/PROFILE).read_text()
    helper = guard.HELPER.read_text()
    files = transformed_files(files, original, helper)
    # This root build-policy change is NOT a dependency-source waiver.
    for ref in view['references'].values():
        relative = Path(ref['after']).relative_to(destination)
        if Path(PROFILE).is_relative_to(relative):
            raise ValueError('guard profile overlaps dependency source contract')
    baseline = dict(files=files, links={spec['relative_path']:spec['raw_target']},
                    dirs=directories(origin))
    return dict(schema=1, stage=STAGE, origin=str(origin), destination=str(destination),
        parent_contract=str(relocation.PARENT), parent_sha256=relocation.PARENT_SHA,
        audit_path=str(native.AUDIT), audit_sha256=native.AUDIT_SHA,
        origin_tree=before, native_plans=plans, baseline=baseline,
        comparison_contract=view, link_spec=spec,
        guard_proof=dict(profile=PROFILE, before=PROFILE_SHA, helper_sha256=HELPER_SHA,
                         after=PROPOSED_SHA, exception='exact SDK STATIC_LIBRARY __idf_efuse; nonimported'),
        lock_unchanged=True, config_unchanged=True,
        strict_graph_accepted=False, deployment_ready=False)


def prepare(destination):
    destination = relocation.safe_path(destination)
    if destination.parent.exists() or destination.parent.is_symlink():
        raise ValueError('fresh destination required; no adoption or overwrite')
    value = derive(destination)  # All changes/provenance checked BEFORE first write.
    origin = Path(value['origin'])
    destination.parent.mkdir()
    shutil.copytree(origin, destination, symlinks=True,
                    ignore=shutil.ignore_patterns(*sorted(relocation.SKIP)))
    (destination/relocation.BOARD).write_bytes(relocation.board_text(origin, destination))
    for plan in value['native_plans'].values():
        p = destination/plan['relative']
        if native.graph.sha(p) != plan['before']:
            raise ValueError('native manifest changed during guarded copy')
        p.write_text(native.yaml.safe_dump(plan['data'], sort_keys=False))
        ManifestManager(p.parent, p.parent.name).load()
    (destination/PROFILE).write_text(profile_payload((origin/PROFILE).read_text(), guard.HELPER.read_text()))
    if envelope.tree(destination) != value['baseline']:
        raise ValueError('complete guarded candidate tree differs')
    if any((origin/n).samefile(destination/n) for n in value['baseline']['files']):
        raise ValueError('guarded copy shares immutable source inode')
    if relocation.tree_inventory(origin, value['link_spec']) != value['origin_tree']:
        raise ValueError('immutable origin changed during guarded preparation')
    with (destination.parent/RECEIPT).open('x') as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
    return value


def checked_receipt(path, digest):
    path = relocation.safe_path(path)
    value = envelope.checked_json(path, digest)
    destination = Path(value['destination'])
    if path != destination.parent/RECEIPT or value != derive(destination):
        raise ValueError('guarded receipt location/ancestry differs')
    return value


def policy(receipt, digest):
    value = checked_receipt(receipt, digest)
    return dict(schema=1, stage='guarded_native_configuration_boundary_not_solved',
        destination=value['destination'], receipt_path=str(receipt), receipt_sha256=digest,
        baseline=value['baseline'], comparison_contract=value['comparison_contract'],
        guard_proof=value['guard_proof'], link_spec=value['link_spec'],
        catalog=envelope.catalog(),
        official_pins={str(p):native.graph.sha(relocation.safe_path(p)) for p in envelope.PROVENANCE},
        mutable=sorted(envelope.MUTABLE), required=sorted(envelope.REQUIRED),
        strict_graph_accepted=False, deployment_ready=False)


def preconfigure(receipt, digest):
    plan = policy(receipt, digest)
    actual = envelope.tree(Path(plan['destination']))
    if actual != plan['baseline']:
        raise ValueError('guarded candidate has preexisting/changed paths')
    return plan, dict(stage='native_candidate_sealed_before_configuration',
        policy_sha256=previous.policy_digest(plan), baseline=actual,
        strict_graph_accepted=False, deployment_ready=False)


def boundary(plan, seal, execution):
    # Receipt is rederived against immutable origin, not verified preconfigure again.
    if plan != policy(Path(plan['receipt_path']), plan['receipt_sha256']):
        raise ValueError('guarded configuration policy drift')
    destination = Path(plan['destination'])
    actual = envelope.tree(destination)
    previous.validate_files(plan, seal, execution, actual)
    relocation.checked_link(destination, plan['link_spec'])
    config = json.loads((destination/'build/config/sdkconfig.json').read_text())
    description = json.loads((destination/'build/project_description.json').read_text())
    if not isinstance(config, dict) or not isinstance(description, dict):
        raise ValueError('generated JSON must be objects')
    return dict(status='guarded_configuration_envelope_verified_graph_not_checked',
        files=actual, comparison_contract=copy.deepcopy(plan['comparison_contract']),
        generated_json=config, description=description,
        strict_graph_accepted=False, deployment_ready=False)


def target_gate(ninja_text):
    graph = guard.ninja_graph(ninja_text)
    ordinary = {n:guard.dependency_path(graph, n) for n in ORDINARY}
    denied = {n:guard.dependency_path(graph, n) for n in DENIED}
    if any(ordinary.values()):
        raise ValueError('ordinary build still depends on device-deny target: '+json.dumps(ordinary))
    if not all(denied.values()):
        raise ValueError('device/host action lost deny dependency: '+json.dumps(denied))
    return dict(status='real_ninja_target_safety_verified_not_built',
        ordinary=ordinary, denied=denied, ordinary_count=len(ordinary), denied_count=len(denied),
        ninja_sha256=envelope.digest(ninja_text.encode()), deployment_ready=False)
