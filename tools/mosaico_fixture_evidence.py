"""Append-only full fixture snapshots and exact differences, without running builds."""
from pathlib import Path
import difflib
import hashlib
import json
import shutil


def _directory(value):
    path = Path(value)
    if not path.is_absolute() or path != path.resolve() or not path.is_dir():
        raise ValueError('directory must be existing, absolute, canonical and unlinked')
    return path


def inventory(root):
    root = _directory(root)
    result = {}
    for path in sorted(root.rglob('*')):
        if path.is_symlink():
            raise ValueError('linked evidence input')
        key = path.relative_to(root).as_posix()
        if path.is_dir():
            result[key] = dict(type='directory')
        elif path.is_file():
            data = path.read_bytes()
            result[key] = dict(type='file', bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
        else:
            raise ValueError('non-regular evidence input')
    return result


def capture(root, destination):
    root = _directory(root)
    destination = Path(destination)
    _directory(destination.parent)
    if (not destination.is_absolute() or destination != destination.resolve() or
            destination.exists() or destination.is_symlink() or
            destination.is_relative_to(root) or root.is_relative_to(destination)):
        raise ValueError('snapshot must be a fresh external canonical path')
    before = inventory(root)
    destination.mkdir()
    files = destination / 'files'
    files.mkdir()
    for name, item in before.items():
        target = files / name
        if item['type'] == 'directory':
            target.mkdir()
        else:
            shutil.copyfile(root / name, target)
    if inventory(root) != before or inventory(files) != before:
        raise ValueError('input changed during capture')
    with (destination / 'manifest.json').open('x') as stream:
        json.dump(dict(source=str(root), entries=before), stream, indent=2)
    return before


def _snapshot(path):
    path = _directory(path)
    manifest = path / 'manifest.json'
    if manifest.is_symlink():
        raise ValueError('linked manifest')
    entries = json.loads(manifest.read_text())['entries']
    # Re-inventory also rejects links and verifies exact tree, contents and absence.
    if inventory(path / 'files') != entries:
        raise ValueError('snapshot changed')
    return entries


def difference(before, after):
    before, after = _directory(before), _directory(after)
    left, right = _snapshot(before), _snapshot(after)
    changes = []
    for name in sorted(left.keys() & right.keys()):
        a, b = left[name], right[name]
        if a == b:
            continue
        item = dict(path=name, before=a, after=b)
        if a['type'] == b['type'] == 'file':
            old, new = (before / 'files' / name).read_bytes(), (after / 'files' / name).read_bytes()
            offsets = [i for i in range(max(len(old), len(new)))
                       if i >= min(len(old), len(new)) or old[i] != new[i]]
            item.update(changed_bytes=len(offsets), first_offset=offsets[0], last_offset=offsets[-1],
                        first_offsets=offsets[:64])
            try:
                if b'\0' in old or b'\0' in new:
                    raise UnicodeError()
                lines = list(difflib.unified_diff(old.decode('utf-8').splitlines(),
                    new.decode('utf-8').splitlines(), fromfile='before/' + name, tofile='after/' + name))
                item.update(text_diff=lines[:200], text_diff_truncated=len(lines) > 200)
            except UnicodeError:
                item['binary'] = True
        changes.append(item)
    added, removed = sorted(right.keys() - left.keys()), sorted(left.keys() - right.keys())
    return dict(equal=not (added or removed or changes), added=added, removed=removed, changed=changes)
