"""Source inserted into the isolated builder; no font/resource policy relaxation."""

FONT_HELPER = '''
def _loom_stable_fonts(scene, cwd, staged_root, source_root, prepared_root=None):
    import hashlib
    import json
    cwd = _loom_plain_path(cwd)
    staged_root = _loom_plain_path(staged_root)
    source_root = _loom_plain_path(source_root)
    if (not cwd.is_relative_to(staged_root) or
            staged_root.is_relative_to(source_root) or source_root.is_relative_to(staged_root)):
        raise RuntimeError("font roots must be distinct, with cwd inside staged UI")
    scene = Path(scene)
    scene = _loom_plain_path(scene if scene.is_absolute() else cwd / scene)
    if not scene.is_file() or (not scene.is_relative_to(staged_root) and
            (prepared_root is None or scene.parent != _loom_plain_path(prepared_root))):
        raise RuntimeError("scene is outside this invocation")
    value = json.loads(scene.read_text())
    receipts = []
    changed = False

    def walk(item):
        nonlocal changed
        if isinstance(item, dict):
            for key, reference in item.items():
                if key == "font":
                    if not isinstance(reference, str) or not reference:
                        raise RuntimeError("font must be a nonempty file reference")
                    raw = Path(reference)
                    raw = raw if raw.is_absolute() else cwd / raw
                    # Reject symlinks even in lexical link/../ segments before abspath.
                    if any(p.is_symlink() for p in (raw, *raw.parents)):
                        raise RuntimeError("linked font path")
                    font = _loom_plain_path(Path(os.path.abspath(raw)))
                    if not font.is_relative_to(staged_root) or not font.is_file():
                        raise RuntimeError("font escapes staged UI or is missing")
                    relative = font.relative_to(staged_root)
                    original = _loom_plain_path(source_root / relative)
                    if not original.is_file() or not font.stat().st_size or not original.stat().st_size:
                        raise RuntimeError("font source is missing or empty")
                    def digest(path):
                        with path.open("rb") as stream:
                            return hashlib.file_digest(stream, "sha256").hexdigest()
                    content = digest(font)
                    if content != digest(original):
                        raise RuntimeError("staged font differs from original source")
                    stable = Path(os.path.relpath(font, cwd)).as_posix()
                    receipts.append(dict(relative=relative.as_posix(), sha256=content,
                                         bytes=font.stat().st_size, reference=stable))
                    changed = changed or reference != stable
                    item[key] = stable
                else:
                    walk(reference)
        elif isinstance(item, list):
            for child in item:
                walk(child)

    walk(value)
    if not receipts:
        raise RuntimeError("scene has no verified font")
    # No file mutation until every font in the JSON has passed source/content checks.
    if changed:
        scene.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\\n")
    return receipts


'''
