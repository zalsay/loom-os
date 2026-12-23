"""V2 configuration envelope: preserve source proof, correct census ordering.

The frozen session258 source and V8 parent stay immutable. A finite census of
historical configure outputs is a path/type envelope, NOT proof of a new solve.
Unknown files, links, hardlinks, firmware outputs and source edits fail closed.
No subprocess, configure, copy, download, device or cleanup operation lives here.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import stat

import yaml
from tools import mosaico_graph_relocation_v2 as relocation

ROOT = relocation.ROOT
BASE_RECEIPT = relocation.BUILDS/'2026-11-02-legacy-build-258/SOURCE.RELOCATION.json'
BASE_SHA = '3d790be606b6c0fb62b1c1790196713c1dff0582e5267eee707b77ddbd987867'
REFERENCE_BUILD = relocation.BUILDS/'2026-10-31-legacy-build-233/source/build'
# sha256 of `rg --sort path` / shasum lines: component order, absolute names.
REFERENCE_SHA = 'd6193dba777e2da099f2f4e12c5278c12cc8f79df466f762370893c088c0074a'
SDK = relocation.BUILDS/'2026-10-27-native-control-01/esp-idf'
SITE = ROOT/'firmware/.build-cache/idf-tools/python_env/idf6.2_py3.12_env/lib/python3.12/site-packages'
PROVENANCE = (
    SDK/'tools/cmake/kconfig.cmake', SDK/'tools/cmake/project.cmake',
    SDK/'tools/cmake/build.cmake', SDK/'tools/cmake/project_description.json.in',
    SITE/'kconfgen/core.py', SITE/'esp_kconfiglib/core.py',
    SITE/'idf_component_tools/lock/manager.py',
    SITE/'idf_component_manager/dependencies.py',
    SITE/'idf_component_manager/prepare_components/prepare.py',
)
PROBES = frozenset('build/CMakeFiles/4.0.3/'+n for n in (
    'CMakeDetermineCompilerABI_C.bin', 'CMakeDetermineCompilerABI_CXX.bin',
    'CompilerIdC/a.out', 'CompilerIdCXX/a.out'))
REQUIRED = frozenset(('dependencies.lock', 'sdkconfig',
    'build/config/sdkconfig.json', 'build/project_description.json',
    'build/CMakeCache.txt', 'build/build.ninja'))
MUTABLE = frozenset(('dependencies.lock', 'sdkconfig'))


def digest(value):
    return hashlib.sha256(value).hexdigest()


def relative(name):
    if (not isinstance(name, str) or not name or name != Path(name).as_posix()
            or Path(name).is_absolute() or any(n in ('', '.', '..') for n in name.split('/'))
            or '\\' in name or '\x00' in name or '\n' in name):
        raise ValueError('noncanonical output path')
    return name


def tree(root):
    """Walk without following links, including dotfiles and empty directories."""
    root = relocation.safe_path(root)
    if not root.is_dir():
        raise ValueError('candidate root missing')
    files, links, dirs = {}, {}, []
    def walk_error(error):
        raise error
    for folder, children, names in os.walk(root, followlinks=False, onerror=walk_error):
        for name in sorted(children + names):
            path = Path(folder)/name
            rel = relative(path.relative_to(root).as_posix())
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode):
                links[rel] = os.readlink(path)
            elif stat.S_ISDIR(info.st_mode):
                dirs.append(rel)
            elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                files[rel] = relocation.graph.sha(path)
            else:
                raise ValueError('nonregular/shared candidate path: '+rel)
    return dict(files=dict(sorted(files.items())), links=dict(sorted(links.items())), dirs=sorted(dirs))


def checked_json(path, expected_sha):
    """Load a caller-pinned policy/seal without accepting links or shared files."""
    path = relocation.safe_path(path)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError('pinned JSON must be an unshared regular file')
    data = path.read_bytes()
    if digest(data) != expected_sha:
        raise ValueError('pinned JSON digest differs')
    value = json.loads(data)
    if not isinstance(value, dict):
        raise ValueError('pinned JSON must be an object')
    return value


def catalog():
    data = tree(REFERENCE_BUILD)
    if data['links']:
        raise ValueError('reference output link')
    lines = ''.join(f'{h}  {REFERENCE_BUILD/n}\n' for n, h in sorted(data['files'].items(), key=lambda item: tuple(item[0].split('/'))))
    if digest(lines.encode()) != REFERENCE_SHA:
        raise ValueError('historical configure-output census drift')
    paths = []
    for n in data['files']:
        n = 'build/'+n
        if n == 'build/component_manager_run_counter.31068':
            n = 'build/component_manager_run_counter.{cmake_pid}'
        elif n in ('build/log/idf_py_stderr_output_31068', 'build/log/idf_py_stdout_output_31068'):
            n = n.replace('31068', '{idf_pid}')
        if Path(n).suffix in ('.bin', '.out', '.o', '.a', '.elf', '.map', '.d') and n not in PROBES:
            raise ValueError('firmware/compiled output in configuration catalog')
        paths.append(n)
    return dict(reference=str(REFERENCE_BUILD), sha256=REFERENCE_SHA,
                files=sorted(paths), dirs=['build']+['build/'+n for n in data['dirs']],
                probes=sorted(PROBES), scope='exact historical path envelope, not semantic evidence')


def derive(receipt, destination):
    parent = relocation.load_parent(Path(receipt['parent_contract']), receipt['parent_contract_sha256'])
    origin = Path(parent['new_root'])
    destination = relocation.destination_path(destination, origin)
    if destination == Path(receipt['destination']):
        raise ValueError('immutable session258 source is not a configuration candidate')
    files = relocation.expected_files(receipt['origin_files'], origin, destination)
    return files, relocation.comparison_view(parent, origin, destination, files)


def freeze(destination):
    """Read-only plan; does not prepare a source or authorize configuration."""
    relocation.verify(BASE_RECEIPT, BASE_SHA)
    receipt = json.loads(BASE_RECEIPT.read_text())
    destination = relocation.safe_path(destination)
    if destination.parent.exists():
        raise ValueError('plan destination must be fresh, never adopted')
    files, _ = derive(receipt, destination)
    return dict(schema=1, stage='configuration_boundary_planned_not_prepared',
        base_receipt=str(BASE_RECEIPT), base_sha256=BASE_SHA, destination=str(destination),
        baseline=tree(Path(receipt['destination'])), expected_files=files,
        link_spec=receipt['upstream_link_proof'], catalog=catalog(),
        official_pins={str(p):relocation.graph.sha(relocation.safe_path(p)) for p in PROVENANCE},
        mutable=sorted(MUTABLE), required=sorted(REQUIRED), optional_backup='sdkconfig.old',
        strict_graph_accepted=False, deployment_ready=False)


def verify_plan(plan):
    if (plan.get('schema') != 1 or plan.get('stage') != 'configuration_boundary_planned_not_prepared'
            or plan.get('base_receipt') != str(BASE_RECEIPT) or plan.get('base_sha256') != BASE_SHA
            or plan.get('strict_graph_accepted') is not False or plan.get('deployment_ready') is not False
            or plan.get('mutable') != sorted(MUTABLE) or plan.get('required') != sorted(REQUIRED)
            or plan.get('optional_backup') != 'sdkconfig.old'):
        raise ValueError('configuration policy identity differs')
    relocation.verify(BASE_RECEIPT, BASE_SHA)
    receipt = json.loads(BASE_RECEIPT.read_text())
    expected, _ = derive(receipt, Path(plan['destination']))
    if (expected != plan['expected_files'] or plan['baseline'] != tree(Path(receipt['destination']))
            or plan['link_spec'] != receipt['upstream_link_proof'] or catalog() != plan['catalog']):
        raise ValueError('configuration input/catalog drift')
    pins = {str(p):relocation.graph.sha(relocation.safe_path(p)) for p in PROVENANCE}
    if pins != plan['official_pins']:
        raise ValueError('official output generator drift')
    return receipt


def preconfigure(plan, receipt_path, receipt_sha):
    """Seal an independently prepared future candidate before any configuration."""
    base = verify_plan(plan)
    receipt_path = relocation.safe_path(receipt_path)
    destination = Path(plan['destination'])
    if receipt_path != destination.parent/relocation.RECEIPT:
        raise ValueError('candidate receipt is not at the exact planned destination')
    result = relocation.verify(receipt_path, receipt_sha)
    candidate = json.loads(receipt_path.read_text())
    expected, view = derive(base, destination)
    if (candidate['origin_files'] != base['origin_files'] or candidate['destination_files'] != expected
            or candidate['comparison_view'] != view or candidate['destination'] != str(destination)
            or candidate['upstream_link_proof'] != plan['link_spec']):
        raise ValueError('candidate does not derive from the frozen source proof')
    data = tree(destination)
    if (data['files'] != expected or data['links'] != plan['baseline']['links']
            or data['dirs'] != plan['baseline']['dirs']):
        raise ValueError('candidate has extra/missing preconfiguration paths')
    return dict(stage='candidate_sealed_before_configuration',
        plan_sha256=digest(json.dumps(plan, sort_keys=True).encode()),
        receipt_path=str(receipt_path), receipt_sha256=receipt_sha, baseline=data,
        review=result, strict_graph_accepted=False, deployment_ready=False)


def output_names(plan, execution):
    if (set(execution) != {'cmake_pid', 'idf_pid'} or
            any(type(v) is not int or v <= 0 for v in execution.values())):
        raise ValueError('exact recorded CMake and IDF pids required')
    return {relative(n.format(**execution)) for n in plan['catalog']['files']}


def boundary(plan, seal, execution):
    """Verify the filesystem envelope only; never claim a solved graph here."""
    base = verify_plan(plan)
    destination = Path(plan['destination'])
    checked_json(seal['receipt_path'], seal['receipt_sha256'])
    if (seal.get('stage') != 'candidate_sealed_before_configuration'
            or seal.get('plan_sha256') != digest(json.dumps(plan, sort_keys=True).encode())
            or seal.get('receipt_path') != str(destination.parent/relocation.RECEIPT)
            or relocation.graph.sha(Path(seal['receipt_path'])) != seal['receipt_sha256']
            or seal.get('strict_graph_accepted') is not False or seal.get('deployment_ready') is not False):
        raise ValueError('preconfiguration seal drift')
    before = seal['baseline']
    if (before['files'] != plan['expected_files'] or before['links'] != plan['baseline']['links']
            or before['dirs'] != plan['baseline']['dirs']):
        raise ValueError('seal does not match original inputs')
    files = tree(destination)
    if files['links'] != before['links']:
        raise ValueError('link identity changed')
    allowed = output_names(plan, execution)
    if any(n not in before['files'] and n not in allowed and n != 'sdkconfig.old' for n in files['files']):
        raise ValueError('unknown generated/source file')
    if not set(before['files']) <= set(files['files']):
        raise ValueError('original input removed')
    for n, h in before['files'].items():
        if n not in MUTABLE and files['files'][n] != h:
            raise ValueError('immutable source changed: '+n)
    if not REQUIRED <= set(files['files']):
        raise ValueError('missing real configuration outputs')
    dirs = set(before['dirs']) | set(plan['catalog']['dirs'])
    if not set(before['dirs']) <= set(files['dirs']) or not set(files['dirs']) <= dirs:
        raise ValueError('missing input or unknown generated/source directory')
    if files['files']['dependencies.lock'] == before['files']['dependencies.lock']:
        raise ValueError('old lock is not a new official solution')
    backup = files['files'].get('sdkconfig.old')
    if backup is not None and backup != before['files']['sdkconfig']:
        raise ValueError('sdkconfig.old does not preserve the sealed input')
    relocation.checked_link(destination, plan['link_spec'])
    config = json.loads((destination/'build/config/sdkconfig.json').read_text())
    description = json.loads((destination/'build/project_description.json').read_text())
    if not isinstance(config, dict) or not isinstance(description, dict):
        raise ValueError('generated JSON must be objects')
    # Keep receipt ancestry independent of generated files: NEVER call
    # relocation.verify(candidate) or V8.verify_frozen_inputs(comparison_view).
    expected, view = derive(base, destination)
    if expected != plan['expected_files']:
        raise ValueError('derived input changed')
    return dict(status='configuration_envelope_verified_graph_not_checked',
        files=files, comparison_view=view, generated_json=config, description=description,
        strict_graph_accepted=False, deployment_ready=False)


def solution(plan, seal, execution):
    """Compose pure comparisons only after immutable ancestry and envelope proof."""
    first = boundary(plan, seal, execution)
    view = first['comparison_view']
    effective = relocation.graph.verify_candidate_config(view)
    candidate = yaml.safe_load((Path(plan['destination'])/'dependencies.lock').read_text())
    differences = dict(lock=relocation.graph.lock_differences(view, candidate),
        cmake=relocation.graph.cmake_differences(view, first['description']))
    if any(differences.values()):
        raise ValueError('strict candidate graph differences: '+json.dumps(differences, sort_keys=True))
    last = boundary(plan, seal, execution)
    if first != last or effective != relocation.graph.verify_candidate_config(view):
        raise ValueError('candidate changed during verification')
    return dict(status='strict_config_lock_cmake_verified_not_deployable',
        effective_config=effective, nodes=len(view['expected_nodes']),
        source_references=len(view['references']), strict_graph_accepted=True, deployment_ready=False)
