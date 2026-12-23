"""Independent nine-file overlay: source-verified stable relative font inputs.

v1 and old failure evidence remain frozen. This only emits into a new external
folder; it does not prepare, configure, compile firmware, or contact a device.
"""
from __future__ import annotations

import argparse
import difflib
import json
from pathlib import Path

from tools import mosaico_generated_outputs as legacy
from tools.mosaico_stable_font_source import FONT_HELPER

PINS = dict(legacy.PINS)
UI, CLAW, LUA, SYNC = legacy.UI, legacy.CLAW, legacy.LUA, legacy.SYNC
sha, replace = legacy.sha, legacy.replace
TOOL_PINS = {
    'mosaico_generated_outputs.py': '25d38aa805262a5e579f38af9e1c72bfbae15a9d9f742a2f406e3af94ebc3e19',
    'mosaico_generated_outputs_ui.py': '28e9b49ec5c0f1d4364a97036ec1a56563b217b859d2972fa7e18833d3ae0f52',
}


def transform(name: str, original: bytes) -> bytes:
    for filename, expected in TOOL_PINS.items():
        if sha(Path(__file__).with_name(filename).read_bytes()) != expected:
            raise ValueError('frozen v1 implementation changed: ' + filename)
    result = legacy.transform(name, original)
    if name != UI + 'tools/generate_bundle.py':
        return result
    text = result.decode()
    text = replace(text, 'def _build_scene(', FONT_HELPER + 'def _build_scene(')
    text = replace(text, '                *, profile: Path | None = None, generator: Path | None = None,\n'
                   '                bundle_name: str | None = None, gsp_root: Path | None = None) -> Path:\n'
                   '    module_dir = module_dir.resolve()',
                   '                *, profile: Path | None = None, generator: Path | None = None,\n'
                   '                bundle_name: str | None = None, gsp_root: Path | None = None,\n'
                   '                font_source_root: Path, staged_root: Path) -> Path:\n'
                   '    module_dir = module_dir.resolve()')
    text = replace(text, '    def run(*args: str | Path) -> None:\n'
                   '        subprocess.run([str(arg) for arg in args], cwd=scene_dir, env=env, check=True)',
                   '    def run(*args: str | Path) -> None:\n'
                   '        if args[0] == gspc and len(args) > 2 and args[1] in ("build", "pack"):\n'
                   '            inputs = [args[2]] if args[1] == "build" else args[2:args.index("--profile")]\n'
                   '            for scene in inputs:\n'
                   '                _loom_stable_fonts(scene, scene_dir, staged_root, font_source_root,\n'
                   '                                   out / "prepared" if module == "welcome" else None)\n'
                   '        subprocess.run([str(arg) for arg in args], cwd=scene_dir, env=env, check=True)')
    text = replace(text, '                              generator=staged_generator, bundle_name=bundle_name, gsp_root=gsp_root)',
                   '                              generator=staged_generator, bundle_name=bundle_name, gsp_root=gsp_root,\n'
                   '                              font_source_root=root, staged_root=staged)')
    compile(text, name, 'exec')
    return text.encode()


def derive(source: Path) -> tuple[dict[str, bytes], dict]:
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
    return outputs, dict(schema=2, files=receipts, source=str(source),
                         font_policy='relative_to_original_cwd_verified_against_original_source_sha256',
                         prepared=False, configured=False, built=False, deployment_ready=False)


def emit(source: Path, destination: Path) -> dict:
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
