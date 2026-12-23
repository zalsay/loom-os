"""Fresh, copy-only derivation of the reviewed V8 source graph.

The parent contract and ALL of its pins remain authoritative and unchanged.
This separate receipt proves complete source-copy identity and one exact board
diagnostic path relocation. It does not configure, solve, compile or deploy.
"""
import copy
import hashlib
import json
from pathlib import Path
import re
import shutil
import stat

from tools import mosaico_strict_graph_v8 as graph

ROOT = Path(__file__).resolve().parents[1]
BUILDS = graph.preparation.BUILDS
ARCHIVES = ROOT / 'copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录'
PARENT = ARCHIVES / '2026-11-01-ep04-strict-graph-255/GRAPH.CONTRACT.json'
PARENT_SHA = '160f6f3fcd1b6f86001377cc966ed4c6b6bd63c8e9c652e42515acf315900f1e'
BOARD = 'components/gen_bmgr_codes/CMakeLists.txt'
RECEIPT = 'SOURCE.RELOCATION.json'
SKIP = {'.git', '__pycache__', '.DS_Store'}


def digest_bytes(value):
    return hashlib.sha256(value).hexdigest()


def safe_path(path):
    path = Path(path)
    if not path.is_absolute() or '..' in path.parts:
        raise ValueError('absolute canonical path required')
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError('symlink path or parent')
    return path


def tree_files(root):
    """Full regular-file tree, not just selected component roots."""
    root = safe_path(root)
    if not root.is_dir():
        raise ValueError('source root unavailable')
    if any((root/n).exists() or (root/n).is_symlink() for n in ('build', 'managed_components')):
        raise ValueError('prepared source already configured or managed')
    files = {}
    for p in sorted(root.rglob('*')):
        rel = p.relative_to(root)
        if any(part in SKIP for part in rel.parts):
            continue
        mode = p.lstat().st_mode
        if stat.S_ISDIR(mode):
            continue
        if not stat.S_ISREG(mode):
            raise ValueError('nonregular source input: ' + rel.as_posix())
        files[rel.as_posix()] = graph.sha(p)
    if not {'CMakeLists.txt', 'sdkconfig', 'dependencies.lock', BOARD} <= set(files):
        raise ValueError('incomplete prepared source tree')
    if any(n.split('/')[0] in {'build', 'managed_components'} for n in files):
        raise ValueError('prepared source already configured or managed')
    return files


def load_parent(path, expected_sha):
    path = safe_path(path)
    if not path.is_file() or graph.sha(path) != expected_sha:
        raise ValueError('parent contract digest differs')
    parent = json.loads(path.read_text())
    if (parent.get('graph_revision') != 8 or parent.get('schema') != 3
            or parent.get('stage') != 'prepared_graph_contract_not_solved'
            or parent.get('strict_graph_accepted') is not False
            or parent.get('deployment_ready') is not False):
        raise ValueError('parent must be the unaccepted V8 preparation contract')
    graph.verify_frozen_inputs(parent)
    return parent


def destination_path(destination, origin):
    destination, origin = safe_path(destination), safe_path(origin)
    if (destination.name != 'source' or destination.parent.parent != BUILDS
            or not re.fullmatch(r'\d{4}-\d{2}-\d{2}-legacy-build-\d+', destination.parent.name)):
        raise ValueError('fresh isolated legacy build destination required')
    if destination == origin or destination.is_relative_to(origin) or origin.is_relative_to(destination):
        raise ValueError('source and destination overlap')
    return destination


def board_text(origin, destination):
    old = f'message(STATUS "Board Path: {origin}/boards/esp_mosaico")'.encode()
    new = f'message(STATUS "Board Path: {destination}/boards/esp_mosaico")'.encode()
    value = (origin / BOARD).read_bytes()
    if value.count(old) != 1 or value.count(str(origin).encode()) != 1:
        raise ValueError('generated board diagnostic path contract differs')
    return value.replace(old, new, 1)


def expected_files(origin_files, origin, destination):
    result = dict(origin_files)
    value = board_text(origin, destination)
    if digest_bytes((origin / BOARD).read_bytes()) != origin_files[BOARD]:
        raise ValueError('origin board file changed during relocation')
    result[BOARD] = digest_bytes(value)
    return result


def move_path(value, origin, destination):
    path = safe_path(value)
    if not path.is_relative_to(origin):
        raise ValueError('comparison path outside immutable origin')
    return str(destination / path.relative_to(origin))


def comparison_view(parent, origin, destination, files):
    """Explicit path fields only. Never rewrite selectors, semver or pins."""
    view = copy.deepcopy(parent)
    view['new_root'] = str(destination)
    for ref in view['references'].values():
        relative = Path(ref['after']).relative_to(origin)
        ref['after'] = move_path(ref['after'], origin, destination)
        prefix = relative.as_posix() + '/'
        expected = {p[len(prefix):]: h for p, h in files.items() if p.startswith(prefix)}
        if set(expected) != set(ref['files_after']):
            raise ValueError('selected source inventory differs')
        ref['files_after'] = expected
    fields = {
        'historical_substitutions': ('after_owner', 'replacement_root'),
        'root_override_proofs': ('replacement_root', 'root_manifest'),
        'git_constraint_proofs': ('after_owner',),
        'inactive_identity_proofs': ('after_owner',),
        'declaration_proofs': ('after_owner',),
    }
    for group, names in fields.items():
        for proof in view[group]:
            for name in names:
                proof[name] = move_path(proof[name], origin, destination)
            if group == 'root_override_proofs':
                for owner in proof['owners'].values():
                    owner['after_owner'] = move_path(owner['after_owner'], origin, destination)
    for proof in view['inactive_local_sources']['proofs']:
        for name in ('after_owner', 'after_target'):
            proof[name] = move_path(proof[name], origin, destination)
    # Parent pins still point to the immutable parent. This view MUST NOT be
    # passed to V8.verify_frozen_inputs/verify_solution as a standalone contract.
    view['stage'] = 'relocated_comparison_view_requires_receipt_not_solved'
    return view


def prepare(destination, parent_path=PARENT, parent_sha=PARENT_SHA):
    parent = load_parent(parent_path, parent_sha)
    origin = safe_path(parent['new_root'])
    destination = destination_path(destination, origin)
    if destination.parent.exists():
        raise ValueError('destination parent already exists; no adoption or overwrite')
    before = tree_files(origin)
    expected = expected_files(before, origin, destination)
    view = comparison_view(parent, origin, destination, expected)
    destination.parent.mkdir()
    shutil.copytree(origin, destination, symlinks=False,
                    ignore=shutil.ignore_patterns(*sorted(SKIP)))
    (destination / BOARD).write_bytes(board_text(origin, destination))
    actual = tree_files(destination)
    if actual != expected:
        raise ValueError('complete relocated source content differs')
    for name in actual:
        if (origin / name).samefile(destination / name):
            raise ValueError('copy unexpectedly shares source inode')
    if tree_files(origin) != before:
        raise ValueError('immutable origin changed during copy')
    load_parent(parent_path, parent_sha)
    report = dict(schema=1, stage='source_relocated_not_configured',
        parent_contract=str(parent_path), parent_contract_sha256=parent_sha,
        origin=str(origin), destination=str(destination),
        origin_files=before, destination_files=actual,
        exact_text_relocations={BOARD: dict(before=before[BOARD], after=actual[BOARD])},
        comparison_view=view, lock_unchanged=True, config_unchanged=True,
        strict_graph_accepted=False, deployment_ready=False)
    with (destination.parent / RECEIPT).open('x') as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    return report


def verify(receipt_path, expected_sha):
    """Verify PRE-CONFIGURE inputs; it deliberately rejects generated changes."""
    receipt_path = safe_path(receipt_path)
    if receipt_path.name != RECEIPT or graph.sha(receipt_path) != expected_sha:
        raise ValueError('relocation receipt digest differs')
    value = json.loads(receipt_path.read_text())
    if (value.get('schema') != 1 or value.get('stage') != 'source_relocated_not_configured'
            or value.get('strict_graph_accepted') is not False
            or value.get('deployment_ready') is not False
            or value.get('lock_unchanged') is not True or value.get('config_unchanged') is not True):
        raise ValueError('invalid relocation preparation state')
    parent = load_parent(value['parent_contract'], value['parent_contract_sha256'])
    origin = safe_path(parent['new_root'])
    destination = destination_path(value['destination'], origin)
    if value['origin'] != str(origin) or receipt_path.parent != destination.parent:
        raise ValueError('relocation receipt location differs')
    before = tree_files(origin)
    actual = tree_files(destination)
    expected = expected_files(before, origin, destination)
    changes = {BOARD: dict(before=before[BOARD], after=expected[BOARD])}
    if (before != value['origin_files'] or actual != expected
            or actual != value['destination_files'] or changes != value['exact_text_relocations']):
        raise ValueError('relocation content or inventory differs')
    if any((origin / n).samefile(destination / n) for n in actual):
        raise ValueError('relocated input shares original inode')
    if comparison_view(parent, origin, destination, expected) != value['comparison_view']:
        raise ValueError('relocation comparison proof differs')
    return dict(status='relocation_verified_not_configured', files=len(actual),
        source_bytes=sum((destination/n).stat().st_size for n in actual),
        references=len(parent['references']), nodes=len(parent['expected_nodes']),
        parent_pins_preserved=len(parent['pins']), text_relocations=1,
        lock_unchanged=True, config_unchanged=True,
        strict_graph_accepted=False, deployment_ready=False)
