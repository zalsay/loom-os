"""Derive an exact nine-file generated-output overlay; never mutate a candidate.

This is a source-pinned patch proposal, not permission to prepare, configure or
build firmware. Call derive() to inspect, emit() only to a new external folder.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
from pathlib import Path

from tools.mosaico_generated_outputs_ui import WRAPPER, SKILL_DIRS

UI = 'components/mosaic_ui/'
CLAW = 'third-party/esp-claw/components/'
LUA = CLAW + 'common/lua_module_builder/tools/'
SYNC = CLAW + 'common/skill_builder/tools/sync_component_skills.py'
PINS = {
    UI + 'tools/generate_bundle.py': '237de59a491add7c4064f3ef3c551117a0ae7aeb36d71bcec21fa20d49964eb1',
    UI + 'common/mosaic_scene_build.cmake': '3906b0e04da92f7d8e9106c4129f068c28069fc724d6887520e910372be69a64',
    UI + 'apps/settings/settings_app.c': '0ca3da28fdd089da5ba988f096014ef37914fd2101dab1804ab77a8bb6686631',
    UI + 'apps/weather/weather_app.c': '7a9b2a99b0fe47f08b7d0cd09dc11b4522637780ec82219c2df62c7dce5c137b',
    CLAW + 'claw_capabilities/cap_boards/CMakeLists.txt': '7b1c56bc5b0cec2dfeb93f776ced249635f102b6210b570c6cad404a31bc318e',
    LUA + 'generate_builtin_modules_skill.py': '899a653c54df7d535f2be677932fca732a37997158767e4b0ab32969fd52f417',
    LUA + 'sync_lua_module_docs.py': '6f7033dbc665e6031ebd07508aa55754391b572de6a74bfbb691be88931c0a06',
    LUA + 'sync_lua_module_resources.py': '4f9050ab3d2d309e6421c771485ee386b78a5839afb86e98dd941166ba4f5c97',
    SYNC: '4756e5161af913fe68f661114cc553fe979a32b0cede3599f68c939846dc978b',
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def replace(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise ValueError(f'exact anchor not unique: {old!r}')
    return text.replace(old, new, 1)


def transform(name: str, original: bytes) -> bytes:
    if name not in PINS or sha(original) != PINS[name]:
        raise ValueError(f'unreviewed source: {name}')
    text = original.decode('utf-8')
    if name == UI + 'tools/generate_bundle.py':
        text = replace(text, 'def build_scene(', 'def _build_scene(')
        text = replace(text, '    env["MOSAIC_GENERATED_DIR"] = str(output_dir)',
                       '    env["MOSAIC_GENERATED_DIR"] = str(output_dir)\n'
                       '    env["MOSAIC_SCENE_OUT_DIR"] = str(scene_dir)')
        text = replace(text, 'tempfile.TemporaryDirectory(prefix="mosaic-")',
                       'tempfile.TemporaryDirectory(prefix="mosaic-", dir=output_dir)')
        text = replace(text, 'def main() -> int:', WRAPPER + 'def main() -> int:')
    elif name == UI + 'common/mosaic_scene_build.cmake':
        text = replace(text, '        set(scene_source_deps)', '''        if(module_slug STREQUAL "settings")
            list(APPEND header_outputs "${out_dir}/loom_icons/settings_root_icon_data.h")
        elseif(module_slug STREQUAL "weather")
            list(APPEND header_outputs "${out_dir}/loom_icons/weather_forecast_icon_data.h")
        endif()

        set(scene_source_deps)''')
    elif name.endswith('/settings_app.c'):
        text = replace(text, '#include "settings_root_icon_data.h"',
                       '#include "loom_icons/settings_root_icon_data.h"')
    elif name.endswith('/weather_app.c'):
        text = replace(text, '#include "weather_forecast_icon_data.h"',
                       '#include "loom_icons/weather_forecast_icon_data.h"')
    elif name == CLAW + 'claw_capabilities/cap_boards/CMakeLists.txt':
        text = replace(text, 'set(CAP_BOARDS_SKILLS_DIR "${COMPONENT_DIR}/skills")',
                       'set(CAP_BOARDS_SKILLS_DIR "${CMAKE_BINARY_DIR}/loom_generated_skills/cap_boards/skills")')
        # No-readme builds deliberately omit/delete board.md.
        text = replace(text, 'add_custom_command(\n',
                       'set(CAP_BOARDS_BYPRODUCTS)\n'
                       'if(EXISTS "${CAP_BOARDS_BOARD_README}")\n'
                       '    list(APPEND CAP_BOARDS_BYPRODUCTS "${CAP_BOARDS_OUTPUT_REFERENCE_MD}")\n'
                       'endif()\n\nadd_custom_command(\n')
        text = replace(text, '    OUTPUT "${CAP_BOARDS_OUTPUT_MD}"',
                       '    OUTPUT "${CAP_BOARDS_OUTPUT_MD}"\n'
                       '    BYPRODUCTS ${CAP_BOARDS_BYPRODUCTS}')
    elif name == LUA + 'generate_builtin_modules_skill.py':
        text = replace(text, "skill_output_dir = Path(__file__).resolve().parents[1] / 'skills'",
                       "skill_output_dir = build_dir / 'loom_generated_skills' / 'lua_module_builder' / 'skills'")
    elif name in {LUA + 'sync_lua_module_docs.py', LUA + 'sync_lua_module_resources.py'}:
        kind = 'DOCS' if name.endswith('docs.py') else 'TESTS'
        old = ("GENERATED_SKILL_DIR = Path(__file__).resolve().parents[1] / 'skills' / 'builtin_lua_modules'\n"
               + ("DOCS_DEST_DIR = GENERATED_SKILL_DIR / 'scripts' / 'docs'" if kind == 'DOCS' else
                  "TESTS_DEST_DIR = GENERATED_SKILL_DIR / 'scripts' / 'builtin' / 'test'"))
        text = replace(text, old, '# Generated skill resources are staged under the active build directory.')
        text = text.replace('picks them up from this source-tree location', 'picks them up from the build staging location')
        assignment = 'output_dir' if kind == 'DOCS' else 'tests_output_dir'
        suffix = "'docs'" if kind == 'DOCS' else "'builtin' / 'test'"
        text = replace(text, f'{assignment} = {kind}_DEST_DIR.resolve()',
                       f"{assignment} = (build_dir / 'loom_generated_skills' / 'lua_module_builder' /\n"
                       f"                        'skills' / 'builtin_lua_modules' / 'scripts' / {suffix})")
    elif name == SYNC:
        text = replace(text, 'def collect_component_skills(sources: list[tuple[str, Path]]) -> dict[str, Path]:',
                       SKILL_DIRS + 'def collect_component_skills(sources: list[tuple[str, Path]], build_dir: Path) -> dict[str, Path]:')
        text = replace(text, "        skills_dir = source_root / 'skills'\n"
                       "        if not skills_dir.is_dir():\n            continue\n\n"
                       "        for skill_dir in sorted(skills_dir.iterdir()):",
                       "        for skill_dir in loom_skill_dirs(source_name, source_root, build_dir):")
        text = replace(text, 'copy_map = collect_component_skills(sources)',
                       'copy_map = collect_component_skills(sources, build_dir)')
    return text.encode('utf-8')


def derive(source: Path) -> tuple[dict[str, bytes], dict]:
    source = Path(source).absolute()
    if source != source.resolve() or not source.is_dir():
        raise ValueError('source must be an existing canonical directory')
    outputs, receipts = {}, {}
    for name, expected in PINS.items():
        path = source / name
        if path != path.resolve() or not path.is_file():
            raise ValueError(f'not a regular pinned source: {name}')
        original = path.read_bytes()
        result = transform(name, original)
        if name.endswith('.py'):
            compile(result, name, 'exec')
        outputs[name] = result
        receipts[name] = dict(before=expected, after=sha(result), bytes=len(result))
    return outputs, dict(schema=1, files=receipts, source=str(source),
                         prepared=False, configured=False, built=False, deployment_ready=False)


def emit(source: Path, destination: Path) -> dict:
    outputs, receipt = derive(source)
    destination = Path(destination).absolute()
    source = Path(source).resolve()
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
