"""V2: preserve one Git-bound upstream documentation symlink, never arbitrary links.

The parent contract and ALL of its pins remain authoritative and unchanged.
This separate receipt proves complete source-copy identity and one exact board
diagnostic path relocation. It does not configure, solve, compile or deploy.
"""
import copy
import hashlib
import json
import os
import subprocess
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
LINK = 'third-party/esp-claw/CLAUDE.md'
TARGET = 'third-party/esp-claw/AGENTS.md'
UPSTREAM_COMMIT = '62aaeed7de8f3055615448620dd00ed39fd6af13'
LINK_BLOB = '47dc3e3d863cfb5727b87d785d09abf9743c0a72'
TARGET_BLOB = '525de5d2930a632fc2b7468dd10a6333dbbfbeff'
TARGET_SHA = '8be146fd88a2146f9659d17d0eff5ea79f1c83ff3a448e2e4ea3366d682d747a'
TARGET_BYTES = 9850


def link_spec():
    return dict(relative_path=LINK, raw_target='AGENTS.md',
                target_relative=TARGET, target_sha256=TARGET_SHA,
                target_bytes=TARGET_BYTES, git_commit=UPSTREAM_COMMIT,
                link_mode='120000', link_blob=LINK_BLOB, link_bytes=9,
                target_mode='100644', target_blob=TARGET_BLOB)


def git_read(repo, *args):
    env = dict(os.environ, GIT_OPTIONAL_LOCKS='0', GIT_NO_REPLACE_OBJECTS='1')
    for key in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_COMMON_DIR', 'GIT_INDEX_FILE',
                'GIT_OBJECT_DIRECTORY', 'GIT_ALTERNATE_OBJECT_DIRECTORIES', 'GIT_NAMESPACE'):
        env.pop(key, None)
    return subprocess.check_output(
        ['git', '--no-optional-locks', '-c', 'core.fsmonitor=false',
         '-C', str(repo), *args], env=env, timeout=15)


def checked_link(root, spec):
    path = root / spec['relative_path']
    safe_path(path.parent)
    if not path.is_symlink() or os.readlink(path) != spec['raw_target']:
        raise ValueError('reviewed documentation link identity differs')
    raw = os.readlink(path)
    if Path(raw).is_absolute() or '..' in Path(raw).parts:
        raise ValueError('documentation link escapes source')
    target = safe_path(path.parent / raw)
    if target != root / spec['target_relative']:
        raise ValueError('documentation target path differs')
    mode = target.lstat()
    if not stat.S_ISREG(mode.st_mode) or mode.st_nlink != 1:
        raise ValueError('documentation target must be an unshared regular file')
    if target.stat().st_size != spec['target_bytes'] or graph.sha(target) != spec['target_sha256']:
        raise ValueError('documentation target content differs')
    raw_bytes = os.fsencode(raw)
    git_id = hashlib.sha1(b'blob ' + str(len(raw_bytes)).encode() + b'\0' + raw_bytes).hexdigest()
    if len(raw_bytes) != spec['link_bytes'] or git_id != spec['link_blob']:
        raise ValueError('documentation link Git blob differs')
    return dict(spec)


def prove_upstream_link(parent):
    spec = link_spec()
    native = safe_path(Path(parent['old_root']))
    repo = safe_path(native / 'third-party/esp-claw')
    if git_read(repo, 'rev-parse', 'HEAD').decode().strip() != spec['git_commit']:
        raise ValueError('documentation upstream commit differs')
    expected = {
        'CLAUDE.md': (spec['link_mode'], spec['link_blob'], spec['link_bytes']),
        'AGENTS.md': (spec['target_mode'], spec['target_blob'], spec['target_bytes']),
    }
    tree = {}
    for record in git_read(repo, 'ls-tree', '-z', '-l', spec['git_commit'],
                           '--', 'CLAUDE.md', 'AGENTS.md').split(b'\0'):
        if not record:
            continue
        fields, name = record.split(b'\t', 1)
        mode, kind, blob, size = fields.decode().split()
        if kind != 'blob' or name.decode() in tree:
            raise ValueError('documentation upstream tree shape differs')
        tree[name.decode()] = (mode, blob, int(size))
    if tree != expected:
        raise ValueError('documentation upstream tree identity differs')
    for name, (_, blob, size) in expected.items():
        data = git_read(repo, 'cat-file', 'blob', spec['git_commit'] + ':' + name)
        actual = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
        if len(data) != size or actual != blob:
            raise ValueError('documentation upstream object differs')
        if name == 'CLAUDE.md' and data != os.fsencode(spec['raw_target']):
            raise ValueError('documentation upstream raw target differs')
        if name == 'AGENTS.md' and digest_bytes(data) != spec['target_sha256']:
            raise ValueError('documentation upstream target digest differs')
    checked_link(native, spec)
    return spec


def digest_bytes(value):
    return hashlib.sha256(value).hexdigest()


def safe_path(path):
    path = Path(path)
    if not path.is_absolute() or '..' in path.parts:
        raise ValueError('absolute canonical path required')
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError('symlink path or parent')
    return path


def tree_inventory(root, spec):
    """No dereference: regular files and one separately proven relative link."""
    root = safe_path(root)
    if not root.is_dir():
        raise ValueError('source root unavailable')
    if any((root/n).exists() or (root/n).is_symlink() for n in ('build', 'managed_components')):
        raise ValueError('prepared source already configured or managed')
    files, links = {}, {}
    for p in sorted(root.rglob('*')):
        rel = p.relative_to(root)
        info = p.lstat()
        if stat.S_ISLNK(info.st_mode):
            if rel.as_posix() != spec['relative_path']:
                raise ValueError('unknown source link: ' + rel.as_posix())
            links[rel.as_posix()] = checked_link(root, spec)
            continue
        if any(part in SKIP for part in rel.parts):
            continue
        if stat.S_ISDIR(info.st_mode):
            continue
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError('nonregular or shared source input: ' + rel.as_posix())
        files[rel.as_posix()] = graph.sha(p)
    if links != {spec['relative_path']: spec}:
        raise ValueError('required documentation link missing')
    if not {'CMakeLists.txt', 'sdkconfig', 'dependencies.lock', BOARD} <= set(files):
        raise ValueError('incomplete prepared source tree')
    return dict(files=files, links=links)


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
    spec = prove_upstream_link(parent)
    before_tree = tree_inventory(origin, spec)
    before = before_tree['files']
    expected = expected_files(before, origin, destination)
    view = comparison_view(parent, origin, destination, expected)
    destination.parent.mkdir()
    shutil.copytree(origin, destination, symlinks=True,
                    ignore=shutil.ignore_patterns(*sorted(SKIP)))
    (destination / BOARD).write_bytes(board_text(origin, destination))
    actual_tree = tree_inventory(destination, spec)
    actual = actual_tree['files']
    if actual != expected or actual_tree['links'] != before_tree['links']:
        raise ValueError('complete relocated source content differs')
    for name in actual:
        if (origin / name).samefile(destination / name):
            raise ValueError('copy unexpectedly shares source inode')
    if tree_inventory(origin, spec) != before_tree:
        raise ValueError('immutable origin changed during copy')
    if prove_upstream_link(load_parent(parent_path, parent_sha)) != spec:
        raise ValueError('upstream link provenance changed during copy')
    report = dict(schema=2, stage='source_relocated_not_configured',
        parent_contract=str(parent_path), parent_contract_sha256=parent_sha,
        origin=str(origin), destination=str(destination),
        origin_files=before, destination_files=actual,
        upstream_link_proof=spec, origin_links=before_tree['links'],
        destination_links=actual_tree['links'],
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
    if (value.get('schema') != 2 or value.get('stage') != 'source_relocated_not_configured'
            or value.get('strict_graph_accepted') is not False
            or value.get('deployment_ready') is not False
            or value.get('lock_unchanged') is not True or value.get('config_unchanged') is not True):
        raise ValueError('invalid relocation preparation state')
    parent = load_parent(value['parent_contract'], value['parent_contract_sha256'])
    origin = safe_path(parent['new_root'])
    destination = destination_path(value['destination'], origin)
    if value['origin'] != str(origin) or receipt_path.parent != destination.parent:
        raise ValueError('relocation receipt location differs')
    spec = prove_upstream_link(parent)
    before_tree = tree_inventory(origin, spec)
    actual_tree = tree_inventory(destination, spec)
    before, actual = before_tree['files'], actual_tree['files']
    if (value['upstream_link_proof'] != spec or value['origin_links'] != before_tree['links']
            or value['destination_links'] != actual_tree['links']
            or before_tree['links'] != actual_tree['links']):
        raise ValueError('relocation link proof differs')
    expected = expected_files(before, origin, destination)
    changes = {BOARD: dict(before=before[BOARD], after=expected[BOARD])}
    if (before != value['origin_files'] or actual != expected
            or actual != value['destination_files'] or changes != value['exact_text_relocations']):
        raise ValueError('relocation content or inventory differs')
    if any((origin / n).samefile(destination / n) for n in actual):
        raise ValueError('relocated input shares original inode')
    if comparison_view(parent, origin, destination, expected) != value['comparison_view']:
        raise ValueError('relocation comparison proof differs')
    return dict(status='relocation_verified_not_configured', files=len(actual), links=len(actual_tree['links']),
        receipt_schema=2, upstream_commit=spec['git_commit'],
        source_bytes=sum((destination/n).stat().st_size for n in actual),
        references=len(parent['references']), nodes=len(parent['expected_nodes']),
        parent_pins_preserved=len(parent['pins']), text_relocations=1,
        lock_unchanged=True, config_unchanged=True,
        strict_graph_accepted=False, deployment_ready=False)

