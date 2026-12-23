"""Offline images-only sandbox: candidate source immutable, generated build writable.

Does not start a process or alter a candidate. Existing configuration inputs and
outputs remain immutable even when they are inside the generated build directory.
"""
import json
from pathlib import Path


def canonical_directory(raw):
    path = Path(raw)
    if not path.is_absolute() or path != path.resolve() or path == Path('/') or not path.is_dir():
        raise ValueError('canonical existing non-root directory required')
    return path


def profile(candidate, protected, watched):
    candidate = canonical_directory(candidate)
    build = canonical_directory(candidate / 'build')
    if build.parent != candidate:
        raise ValueError('build must be the direct unlinked candidate child')
    protected = [canonical_directory(p) for p in protected]
    if not protected or len(set(protected)) != len(protected):
        raise ValueError('unique protected SDK and historical source directories required')
    quoted = lambda p: json.dumps(str(p))
    rules = ['(version 1)(allow default)(deny network*)',
             '(deny file-write* (require-all (subpath ' + quoted(candidate)
             + ') (require-not (subpath ' + quoted(build) + '))))']
    rules.extend('(deny file-write* (subpath ' + quoted(p) + '))' for p in protected)
    paths = set()
    for raw in watched:
        path = Path(raw)
        if not path.is_absolute() or path != path.resolve() or '..' in path.parts or path == Path('/'):
            raise ValueError('canonical watched path required')
        paths.add(path)
    if not paths:
        raise ValueError('configuration watched paths required')
    paths.add(candidate / 'sdkconfig.old')  # Seal absence, never manufacture this file.
    rules.extend('(deny file-write* (literal ' + quoted(p) + '))' for p in sorted(paths))
    return ''.join(rules)
