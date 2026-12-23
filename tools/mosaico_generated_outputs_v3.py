"""Independent correction: fonts are relative to JSON, prepared JSON stays in UI.

Retains v2 source/content/link checks; never mutates an existing candidate.
"""
import argparse
import difflib
import json
from pathlib import Path
from tools import mosaico_generated_outputs_v2 as previous

PINS = dict(previous.PINS)
UI, CLAW, LUA, SYNC = previous.UI, previous.CLAW, previous.LUA, previous.SYNC
sha, replace = previous.sha, previous.replace
FROZEN_TOOLS = {
    'mosaico_generated_outputs_v2.py': 'e2bb8d55d8883ad73b6a6809f62f22fa5e9334eb122941bbf50325cc10fa4497',
    'mosaico_stable_font_source.py': 'b23a60e366a0f3694f856c977b1693b40815a6c1ecffb2a2fe1a1de9c1a53693',
}


def transform(name, original):
    for filename, expected in FROZEN_TOOLS.items():
        if sha(Path(__file__).with_name(filename).read_bytes()) != expected:
            raise ValueError('frozen v2 implementation changed: ' + filename)
    result = previous.transform(name, original)
    if name != UI + 'tools/generate_bundle.py':
        return result
    text = replace(result.decode(), 'raw = raw if raw.is_absolute() else cwd / raw',
                   'raw = raw if raw.is_absolute() else scene.parent / raw')
    text = replace(text, 'stable = Path(os.path.relpath(font, cwd)).as_posix()',
                   'stable = Path(os.path.relpath(font, scene.parent)).as_posix()')
    text = replace(text, '            prepared = out / "prepared"',
                   '            prepared = scene_dir / "loom_prepared"')
    compile(text, name, 'exec')
    return text.encode()


def derive(source):
    source = Path(source).absolute()
    if source != source.resolve() or not source.is_dir():
        raise ValueError('source must be an existing canonical directory')
    outputs, receipts = {}, {}
    for name, expected in PINS.items():
        path = source / name
        if path != path.resolve() or not path.is_file():
            raise ValueError('not a regular pinned source: ' + name)
        result = transform(name, path.read_bytes())
        if name.endswith('.py'):
            compile(result, name, 'exec')
        outputs[name] = result
        receipts[name] = dict(before=expected, after=sha(result), bytes=len(result))
    return outputs, dict(schema=3, files=receipts, source=str(source),
        font_policy='relative_to_each_json_verified_against_original_source_sha256',
        prepared=False, configured=False, built=False, deployment_ready=False)


def emit(source, destination):
    outputs, receipt = derive(source)
    destination, source = Path(destination).absolute(), Path(source).resolve()
    if (destination != destination.resolve() or destination.exists() or
            destination.is_relative_to(source) or source.is_relative_to(destination)):
        raise ValueError('overlay must be a new canonical directory outside source')
    destination.mkdir(parents=False)
    patch = []
    for name, result in outputs.items():
        path = destination / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(result)
        patch.extend(difflib.unified_diff((source / name).read_text().splitlines(keepends=True),
                     result.decode().splitlines(keepends=True), fromfile='a/' + name, tofile='b/' + name))
    (destination / 'generated-outputs.patch').write_text(''.join(patch))
    (destination / 'receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')
    return receipt


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--emit-dir', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(emit(args.source, args.emit_dir), indent=2))
