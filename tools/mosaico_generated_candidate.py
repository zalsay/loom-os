"""Prepare a fresh, source-bound nine-file candidate; never configure or build.

Retains guarded-candidate ancestry and dependency semantics. Only content hashes
for the exact reviewed files are rebound; no aliases or manifest edges change.
"""
import copy
import json
from pathlib import Path
import shutil

from idf_component_tools.manager import ManifestManager
from tools import mosaico_guarded_candidate as guarded
from tools import mosaico_generated_outputs_v3 as migration

envelope = guarded.envelope
relocation = guarded.relocation
ARCHIVE = relocation.ARCHIVES / '2026-11-04-ep04-fixture-metadata-287'
CLOSURE_SHA = 'b9f6413c8a441e583e645af1e2e53643dc51e9de5db8669b44d08f1a538b98ee'
OVERLAY_SHA = '70096b1ce30735fd39495e5d8dacbca9ee5d2f8210f5a8b47941644f301b12eb'
RECEIPT = 'GENERATED.CANDIDATE.json'
STAGE = 'generated_outputs_candidate_prepared_not_configured'


def verified_overlay(origin):
    closure = envelope.checked_json(ARCHIVE / 'CLOSURE.json', CLOSURE_SHA)
    receipt_path = ARCHIVE / 'overlay/receipt.json'
    receipt = envelope.checked_json(receipt_path, OVERLAY_SHA)
    if (closure['status'] != 'archive_closed_real_gsp_cmake_fixtures_passed_not_integrated'
            or closure['evidence']['overlay/receipt.json'] != OVERLAY_SHA
            or closure['integrated'] or closure['deployment_ready']):
        raise ValueError('exact successful unintegrated fixture evidence required')
    outputs, derived = migration.derive(origin)
    expected = copy.deepcopy(derived)
    expected['source'] = str(relocation.BUILDS / '2026-11-04-legacy-build-274/source')
    if receipt != expected or len(outputs) != 9:
        raise ValueError('fixture receipt differs from freshly derived nine-file overlay')
    for name, payload in outputs.items():
        path = relocation.safe_path(ARCHIVE / 'overlay' / name)
        digest = migration.sha(payload)
        if (closure['evidence']['overlay/' + name] != digest
                or path.lstat().st_nlink != 1 or not path.is_file()
                or path.read_bytes() != payload):
            raise ValueError('frozen overlay content/type differs: ' + name)
    return outputs, dict(closure_path=str(ARCHIVE / 'CLOSURE.json'),
        closure_sha256=CLOSURE_SHA, receipt_path=str(receipt_path),
        receipt_sha256=OVERLAY_SHA, files=derived['files'], schema=3,
        font_policy=derived['font_policy'])


def content_view(contract, destination, before, after, proof):
    """Pure exact-content delta; never rewrite selectors, identities or edges."""
    if set(before) != set(after) or set(proof) != set(migration.PINS):
        raise ValueError('nine-file inventory differs')
    changed = {name for name in before if before[name] != after[name]}
    if changed != set(proof):
        raise ValueError('not exactly the reviewed nine-file content delta')
    for name, row in proof.items():
        if (row['before'] != migration.PINS[name] or before[name] != row['before']
                or after[name] != row['after'] or type(row['bytes']) is not int
                or row['bytes'] <= 0 or Path(name).name == 'idf_component.yml'):
            raise ValueError('unreviewed source/output identity: ' + name)
    view = copy.deepcopy(contract)
    for reference in view['references'].values():
        relative = Path(reference['after']).relative_to(destination)
        prefix = relative.as_posix() + '/'
        for name in changed:
            if name.startswith(prefix):
                key = name[len(prefix):]
                if reference['files_after'].get(key) != before[name]:
                    raise ValueError('dependency content provenance differs: ' + name)
                reference['files_after'][key] = after[name]
    return view


def derive(destination):
    base = guarded.derive(destination)
    outputs, proof = verified_overlay(Path(base['origin']))
    value = copy.deepcopy(base)
    before = base['baseline']['files']
    after = dict(before)
    for name, payload in outputs.items():
        after[name] = migration.sha(payload)
    value['comparison_contract'] = content_view(base['comparison_contract'],
        Path(base['destination']), before, after, proof['files'])
    value['baseline']['files'] = after
    value.update(schema=2, stage=STAGE, generated_output_proof=proof)
    return value


def prepare(destination):
    destination = relocation.safe_path(destination)
    if destination.parent.exists() or destination.parent.is_symlink():
        raise ValueError('fresh destination required; no adoption or overwrite')
    value = derive(destination)  # All ancestry/content policy checks before writes.
    origin = Path(value['origin'])
    outputs, proof = verified_overlay(origin)
    if proof != value['generated_output_proof']:
        raise ValueError('overlay changed before preparation')
    destination.parent.mkdir()
    shutil.copytree(origin, destination, symlinks=True,
                    ignore=shutil.ignore_patterns(*sorted(relocation.SKIP)))
    (destination / relocation.BOARD).write_bytes(relocation.board_text(origin, destination))
    for plan in value['native_plans'].values():
        path = destination / plan['relative']
        if guarded.native.graph.sha(path) != plan['before']:
            raise ValueError('native manifest changed during copy')
        path.write_text(guarded.native.yaml.safe_dump(plan['data'], sort_keys=False))
        ManifestManager(path.parent, path.parent.name).load()
    (destination / guarded.PROFILE).write_text(guarded.profile_payload(
        (origin / guarded.PROFILE).read_text(), guarded.guard.HELPER.read_text()))
    for name, payload in outputs.items():
        path = destination / name
        if guarded.native.graph.sha(path) != migration.PINS[name]:
            raise ValueError('overlay source changed during copy: ' + name)
        path.write_bytes(payload)
    if envelope.tree(destination) != value['baseline']:
        raise ValueError('complete generated candidate tree differs')
    if any((origin / name).samefile(destination / name) for name in value['baseline']['files']):
        raise ValueError('candidate shares immutable source inode')
    if relocation.tree_inventory(origin, value['link_spec']) != value['origin_tree']:
        raise ValueError('immutable origin changed during preparation')
    with (destination.parent / RECEIPT).open('x') as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
    return value


def checked_receipt(path, digest):
    path = relocation.safe_path(path)
    value = envelope.checked_json(path, digest)
    destination = Path(value['destination'])
    if path != destination.parent / RECEIPT or value != derive(destination):
        raise ValueError('generated candidate receipt location/ancestry differs')
    return value


def policy(receipt, digest):
    value = checked_receipt(receipt, digest)
    return dict(schema=2, stage='generated_outputs_configuration_boundary_not_solved',
        destination=value['destination'], receipt_path=str(receipt), receipt_sha256=digest,
        baseline=value['baseline'], comparison_contract=value['comparison_contract'],
        guard_proof=value['guard_proof'], generated_output_proof=value['generated_output_proof'],
        link_spec=value['link_spec'], catalog=envelope.catalog(),
        official_pins={str(path):guarded.native.graph.sha(relocation.safe_path(path))
                       for path in envelope.PROVENANCE},
        mutable=sorted(envelope.MUTABLE), required=sorted(envelope.REQUIRED),
        strict_graph_accepted=False, deployment_ready=False)


def preconfigure(receipt, digest):
    plan = policy(receipt, digest)
    actual = envelope.tree(Path(plan['destination']))
    if actual != plan['baseline']:
        raise ValueError('generated candidate has preexisting/changed paths')
    return plan, dict(stage='native_candidate_sealed_before_configuration',
        policy_sha256=guarded.previous.policy_digest(plan), baseline=actual,
        strict_graph_accepted=False, deployment_ready=False)


def boundary(plan, seal, execution):
    if plan != policy(Path(plan['receipt_path']), plan['receipt_sha256']):
        raise ValueError('generated configuration policy drift')
    destination = Path(plan['destination'])
    actual = envelope.tree(destination)
    guarded.previous.validate_files(plan, seal, execution, actual)
    relocation.checked_link(destination, plan['link_spec'])
    config = json.loads((destination / 'build/config/sdkconfig.json').read_text())
    description = json.loads((destination / 'build/project_description.json').read_text())
    if not isinstance(config, dict) or not isinstance(description, dict):
        raise ValueError('generated JSON must be objects')
    return dict(status='generated_configuration_envelope_verified_graph_not_checked',
        files=actual, comparison_contract=copy.deepcopy(plan['comparison_contract']),
        generated_json=config, description=description,
        strict_graph_accepted=False, deployment_ready=False)
