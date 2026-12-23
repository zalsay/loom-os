"""Configuration-only boundary for the exact session269 native candidate.

Preconfiguration checks the prepared destination. Postconfiguration rederives
its immutable ancestry but NEVER runs native.verify on generated output.
No configure/build/subprocess/device operation is provided by this module.
"""
import copy
import json
from pathlib import Path

import yaml
from tools import mosaico_config_boundary_v2 as envelope
from tools import mosaico_native_candidate_v2 as native
from tools import mosaico_strict_graph_v9 as names

ROOT = envelope.ROOT
ARCHIVE = native.relocation.ARCHIVES/'2026-11-03-ep04-native-candidate-v2-269'
DESTINATION = native.relocation.BUILDS/'2026-11-03-legacy-build-269/source'
RECEIPT = DESTINATION.parent/native.RECEIPT
RECEIPT_SHA = 'e7b877474741c3be23ee3427e6ef32a84f45115c73895524c2f8845399c75f74'
CONTRACT_SHA = 'e34ee0e3e1d51fd6bfef2282ae18f8983b71b02a36b6cb063a857b28eb299a14'
BEFORE_SHA = 'bbaa713dea110fc2a00c40e1e89dcf6b0ebe02d37bac71ed5666bcdda1f5cc73'


def policy_digest(plan):
    return envelope.digest(json.dumps(plan, sort_keys=True).encode())


def expected_policy():
    """Rederive against immutable ancestors, not the now-mutable destination."""
    receipt = envelope.checked_json(RECEIPT, RECEIPT_SHA)
    contract = envelope.checked_json(ARCHIVE/'NATIVE.CONTRACT.json', CONTRACT_SHA)
    before = envelope.checked_json(ARCHIVE/'CANDIDATE.BEFORE.json', BEFORE_SHA)
    if (receipt['destination'] != str(DESTINATION)
            or receipt['stage'] != 'native_candidate_prepared_not_configured'
            or receipt['comparison_contract'] != contract
            or receipt['strict_graph_accepted'] is not False
            or receipt['deployment_ready'] is not False
            or receipt['lock_unchanged'] is not True or receipt['config_unchanged'] is not True):
        raise ValueError('exact unaccepted native receipt required')
    parent = native.relocation.load_parent(native.relocation.PARENT, native.relocation.PARENT_SHA)
    spec, origin, plans, files, view = native.expected(parent, DESTINATION,
        native.checked_json(native.AUDIT, native.AUDIT_SHA))
    if (receipt['origin_tree'] != origin or receipt['native_plans'] != plans
            or receipt['destination_tree'] != dict(files=files, links=origin['links'])
            or receipt['comparison_contract'] != view or contract != view
            or receipt['upstream_link_proof'] != spec
            or before['files'] != files or before['links'] != {spec['relative_path']:spec['raw_target']}
            or any(n == 'build' or n.startswith('build/') for n in before['dirs'])):
        raise ValueError('native ancestry/before snapshot drift')
    return dict(schema=1, stage='native_configuration_boundary_not_solved',
        destination=str(DESTINATION), receipt_path=str(RECEIPT), receipt_sha256=RECEIPT_SHA,
        contract_sha256=CONTRACT_SHA, before_sha256=BEFORE_SHA, baseline=before,
        comparison_contract=contract, link_spec=spec, catalog=envelope.catalog(),
        official_pins={str(p):native.graph.sha(native.relocation.safe_path(p)) for p in envelope.PROVENANCE},
        mutable=sorted(envelope.MUTABLE), required=sorted(envelope.REQUIRED),
        strict_graph_accepted=False, deployment_ready=False)


def validate_plan(plan):
    if plan != expected_policy():
        raise ValueError('native configuration policy drift')


def preconfigure():
    """Seal once before configure; no writes or configuration are performed."""
    native.verify(RECEIPT, RECEIPT_SHA)
    plan = expected_policy()
    actual = envelope.tree(DESTINATION)
    if actual != plan['baseline']:
        raise ValueError('native candidate has preexisting/changed paths')
    return plan, dict(stage='native_candidate_sealed_before_configuration',
        policy_sha256=policy_digest(plan), baseline=actual,
        strict_graph_accepted=False, deployment_ready=False)


def validate_files(plan, seal, execution, actual):
    """Pure path/content envelope, including hidden files and empty directories."""
    wanted = dict(stage='native_candidate_sealed_before_configuration',
        policy_sha256=policy_digest(plan), baseline=plan['baseline'],
        strict_graph_accepted=False, deployment_ready=False)
    if seal != wanted:
        raise ValueError('native preconfiguration seal drift')
    before = plan['baseline']
    if actual['links'] != before['links']:
        raise ValueError('link identity changed')
    allowed = envelope.output_names(plan, execution)
    present = set(actual['files'])
    if present - set(before['files']) - allowed - {'sdkconfig.old'}:
        raise ValueError('unknown generated/source file')
    if not set(before['files']) <= present:
        raise ValueError('original input removed')
    for n, digest in before['files'].items():
        if n not in envelope.MUTABLE and actual['files'][n] != digest:
            raise ValueError('immutable source changed: '+n)
    if not envelope.REQUIRED <= present:
        raise ValueError('missing real configuration outputs')
    if (not set(before['dirs']) <= set(actual['dirs'])
            or not set(actual['dirs']) <= set(before['dirs']) | set(plan['catalog']['dirs'])):
        raise ValueError('missing input or unknown generated directory')
    if actual['files']['dependencies.lock'] == before['files']['dependencies.lock']:
        raise ValueError('old lock is not a new official solution')
    if actual['files'].get('sdkconfig.old', before['files']['sdkconfig']) != before['files']['sdkconfig']:
        raise ValueError('sdkconfig.old does not preserve sealed input')


def boundary(plan, seal, execution):
    validate_plan(plan)
    destination = Path(plan['destination'])
    actual = envelope.tree(destination)
    validate_files(plan, seal, execution, actual)
    native.relocation.checked_link(destination, plan['link_spec'])
    config = json.loads((destination/'build/config/sdkconfig.json').read_text())
    description = json.loads((destination/'build/project_description.json').read_text())
    if not isinstance(config, dict) or not isinstance(description, dict):
        raise ValueError('generated JSON must be objects')
    return dict(status='native_configuration_envelope_verified_graph_not_checked',
        files=actual, comparison_contract=copy.deepcopy(plan['comparison_contract']),
        generated_json=config, description=description,
        strict_graph_accepted=False, deployment_ready=False)


def compare(contract, candidate, description):
    proofs = names.prove_aliases(contract, candidate, description,
        {name:row[1] for name,row in names.PROVEN.items()})
    spelling = names.spelling_view(candidate, proofs)
    lock_view, roots = native.root_serialization_view(contract, spelling, description)
    differences = dict(lock=native.graph.lock_differences(contract, lock_view),
        cmake=native.graph.cmake_differences(contract, description))
    return dict(short_name_proofs=proofs, root_serialization_proofs=roots,
        differences=differences, strict_graph_accepted=not any(differences.values()),
        deployment_ready=False)


def solution(plan, seal, execution):
    first = boundary(plan, seal, execution)
    contract = first['comparison_contract']
    effective = native.graph.verify_candidate_config(contract)
    lock = yaml.safe_load((Path(plan['destination'])/'dependencies.lock').read_text())
    comparison = compare(contract, lock, first['description'])
    if not comparison['strict_graph_accepted']:
        raise ValueError('strict native candidate graph differences: '+json.dumps(comparison['differences'], sort_keys=True))
    last = boundary(plan, seal, execution)
    if first != last or effective != native.graph.verify_candidate_config(contract):
        raise ValueError('native configured candidate changed during verification')
    return dict(status='strict_native_config_lock_cmake_verified_not_built',
        effective_config=effective, nodes=len(contract['expected_nodes']),
        references=len(contract['references']), comparison=comparison,
        strict_graph_accepted=True, deployment_ready=False)
