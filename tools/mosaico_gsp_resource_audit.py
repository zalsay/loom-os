"""Read-only audit of the actual JSON/font/image inputs passed to real GSPC.

This observes (and never replaces) compilation. A resource receipt is not proof
that GSPC accepted a scene; the corresponding real process must also exit zero.
"""
from pathlib import Path
import hashlib
import json


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def resources(scene, cwd, root):
    cwd, root = Path(cwd).absolute(), Path(root).absolute()
    if cwd != cwd.resolve() or root != root.resolve() or not cwd.is_relative_to(root):
        raise ValueError('noncanonical scene working directory')
    scene = Path(scene)
    if not scene.is_absolute():
        scene = cwd / scene
    if scene != scene.resolve() or not scene.is_file():
        raise ValueError('missing or linked JSON input')
    value = json.loads(scene.read_text())
    found = []

    def walk(item, location='$'):
        if isinstance(item, dict):
            for key, val in item.items():
                if key in ('font', 'image'):
                    if not isinstance(val, str) or not val:
                        raise ValueError('non-file resource reference: ' + location + '.' + key)
                    path = Path(val)
                    if not path.is_absolute():
                        path = cwd / path
                    # Normal relative .. references are permitted, links/escape are not.
                    path = Path(__import__('os').path.abspath(path))
                    if path != path.resolve() or not path.is_relative_to(root) or not path.is_file():
                        raise ValueError('missing, linked or escaping resource: ' + val)
                    if path.stat().st_size == 0:
                        raise ValueError('empty resource: ' + val)
                    found.append(dict(location=location + '.' + key, kind=key,
                                      reference=val, relative=str(path.relative_to(root)),
                                      bytes=path.stat().st_size, sha256=digest(path)))
                walk(val, location + '.' + key)
        elif isinstance(item, list):
            for index, val in enumerate(item):
                walk(val, location + '[' + str(index) + ']')

    walk(value)
    if not any(item['kind'] == 'font' for item in found):
        raise ValueError('scene has no audited font')
    return dict(json_sha256=digest(scene), json_bytes=scene.stat().st_size,
                scene=str(scene), references=found)
