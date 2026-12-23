"""Exact v2 ownership, with font resolution relative to the actual JSON file.

The real v0.9.0 pack failure proves this font basis. Image rules are unchanged.
"""
from pathlib import Path
import json
import os
from tools.mosaico_gsp_resource_audit_v2 import canonical_directory, digest


def resources(scene, cwd, root, generated_root, *, expected_generated_root):
    cwd, root = canonical_directory(cwd), canonical_directory(root)
    generated = canonical_directory(generated_root)
    expected = canonical_directory(expected_generated_root)
    if generated != expected:
        raise ValueError('generated root differs from builder CLI output')
    if (root.name != 'ui' or not root.parent.name.startswith('loom-ui-') or
            root.parent.parent != generated or not cwd.is_relative_to(root)):
        raise ValueError('UI workspace is not owned by this builder output')
    scene = Path(scene)
    if not scene.is_absolute():
        scene = cwd / scene
    if scene != scene.resolve() or not scene.is_file():
        raise ValueError('missing, linked or noncanonical JSON input')
    if not scene.is_relative_to(root):
        if (scene.parent.name != 'prepared' or not scene.parent.parent.name.startswith('mosaic-') or
                scene.parent.parent.parent != generated):
            raise ValueError('JSON is outside this invocation')
    value = json.loads(scene.read_text())
    references = []

    def walk(item, location='$'):
        if isinstance(item, dict):
            for key, val in item.items():
                if key in ('font', 'image'):
                    if not isinstance(val, str) or not val:
                        raise ValueError('non-file resource reference')
                    path = Path(val)
                    if not path.is_absolute():
                        path = (scene.parent if key == 'font' else cwd) / path
                    if any(p.is_symlink() for p in (path, *path.parents)):
                        raise ValueError('linked resource path: ' + val)
                    path = Path(os.path.abspath(path))
                    if path != path.resolve() or not path.is_file() or path.stat().st_size == 0:
                        raise ValueError('missing, linked or empty resource: ' + val)
                    if path.is_relative_to(root):
                        origin, owner = 'source', root
                    elif key == 'image' and path.is_relative_to(generated / 'rotated_assets'):
                        origin, owner = 'generated', generated
                    else:
                        raise ValueError('resource is outside exact source/generated ownership: ' + val)
                    references.append(dict(location=location + '.' + key, kind=key, origin=origin,
                        reference=val, relative=str(path.relative_to(owner)),
                        bytes=path.stat().st_size, sha256=digest(path)))
                walk(val, location + '.' + key)
        elif isinstance(item, list):
            for index, val in enumerate(item):
                walk(val, location + '[' + str(index) + ']')

    walk(value)
    if not any(v['kind'] == 'font' for v in references):
        raise ValueError('scene has no audited font')
    return dict(json_sha256=digest(scene), json_bytes=scene.stat().st_size, scene=str(scene),
                source_root=str(root), generated_root=str(generated), references=references)
