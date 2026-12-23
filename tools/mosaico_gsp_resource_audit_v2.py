"""Exact UI/build ownership for observed real GSPC inputs; v1 remains frozen.

Only images under this invocation's generated/rotated_assets are an additional
resource origin. The expected output is bound by the caller to the builder CLI,
not inferred from an ambient environment variable or an arbitrary build root.
"""
from pathlib import Path
import json
import os
from tools.mosaico_gsp_resource_audit import digest


def canonical_directory(value):
    path = Path(value)
    if not path.is_absolute() or path != path.resolve() or not path.is_dir():
        raise ValueError('missing, linked or noncanonical resource directory')
    return path


def resources(scene, cwd, root, generated_root, *, expected_generated_root):
    cwd, root = canonical_directory(cwd), canonical_directory(root)
    generated = canonical_directory(generated_root)
    expected = canonical_directory(expected_generated_root)
    if generated != expected:
        raise ValueError('generated root differs from builder CLI output')
    # This is the exact tempfile layout used by the pinned migration wrapper.
    if (root.name != 'ui' or not root.parent.name.startswith('loom-ui-') or
            root.parent.parent != generated or not cwd.is_relative_to(root)):
        raise ValueError('UI workspace is not owned by this builder output')
    scene = Path(scene)
    if not scene.is_absolute():
        scene = cwd / scene
    if scene != scene.resolve() or not scene.is_file():
        raise ValueError('missing, linked or noncanonical JSON input')
    if not scene.is_relative_to(root):
        # Welcome's real pack inputs are prepared in the same module output.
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
                        path = cwd / path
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
