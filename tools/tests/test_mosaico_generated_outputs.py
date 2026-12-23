"""Real official generators; fake GSP packaging is NOT a GSPC/build acceptance."""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools import mosaico_generated_outputs as migration

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'firmware/.build-cache/builds/2026-11-04-legacy-build-274/source'
REAL_RUN = subprocess.run


def load(path):
    spec = importlib.util.spec_from_file_location('fixture_' + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def snapshot(root):
    return {str(p.relative_to(root)): (migration.sha(p.read_bytes()), p.stat().st_mtime_ns)
            for p in root.rglob('*') if p.is_file()}


def command(argv, denied=None):
    if denied is not None:
        policy = '(version 1)(allow default)(deny network*)(deny file-write* (subpath ' + json.dumps(str(denied)) + '))'
        argv = ['/usr/bin/sandbox-exec', '-p', policy, *map(str, argv)]
    return REAL_RUN(list(map(str, argv)), env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'},
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60, check=True)


class Fixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='loom-generated-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()

    def ui(self, patched=True):
        root = self.root / 'ui'
        shutil.copytree(SOURCE / migration.UI, root, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        path = root / 'tools/generate_bundle.py'
        if patched:
            path.write_bytes(migration.transform(migration.UI + 'tools/generate_bundle.py', path.read_bytes()))
        return root, load(path)

    def skill_fixture(self):
        source = self.root / 'source'
        for relative in ['common/lua_module_builder', 'common/skill_builder', 'claw_capabilities/cap_boards']:
            shutil.copytree(SOURCE / migration.CLAW / relative, source / relative,
                            ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        for name in migration.PINS:
            if name.startswith(migration.CLAW):
                target = source / name.removeprefix(migration.CLAW)
                target.write_bytes(migration.transform(name, target.read_bytes()))
        module = source / 'lua_module_fixture'
        (module / 'lib').mkdir(parents=True)
        (module / 'test').mkdir()
        (module / 'README.md').write_text('# Fixture module\n')
        (module / 'lib/helper.lua').write_text('return {}\n')
        (module / 'lib/helper.md').write_text('Helper reference\n')
        (module / 'test/example.lua').write_text('assert(true)\n')
        build = self.root / 'build'
        build.mkdir()
        components = {'lua_module_builder': source / 'common/lua_module_builder',
                      'cap_boards': source / 'claw_capabilities/cap_boards',
                      'lua_module_fixture': module}
        (build / 'project_description.json').write_text(json.dumps({'build_component_info': {
            name: {'dir': str(path)} for name, path in components.items()}}))
        return source, build, components

    def generate_skills(self, source, build):
        tools = source / 'common/lua_module_builder/tools'
        command([sys.executable, tools / 'sync_lua_module_docs.py', '--build-dir', build,
                 '--manifest-path', build / 'docs.json'], source)
        command([sys.executable, tools / 'sync_lua_module_resources.py', '--build-dir', build,
                 '--builtin-output-dir', build / 'lua', '--libs-manifest-path', build / 'libs.json',
                 '--tests-manifest-path', build / 'tests.json'], source)
        command([sys.executable, tools / 'generate_builtin_modules_skill.py', '--build-dir', build], source)
        board = build / 'loom_generated_skills/cap_boards/skills/board_hardware_info'
        readme = self.root / 'BOARD.md'
        readme.write_text('# Board reference fixture\n')
        command([sys.executable, source / 'claw_capabilities/cap_boards/tools/generate_board_skill.py',
                 '--metadata-yaml', SOURCE / 'components/gen_bmgr_codes/gen_board_metadata.yaml',
                 '--output-md', board / 'SKILL.md', '--output-reference-md', board / 'references/board.md',
                 '--board-readme', readme], source)


class PatchTests(Fixture):
    def test_nine_exact_sources_and_compile(self):
        outputs, receipt = migration.derive(SOURCE)
        self.assertEqual(len(outputs), 9)
        self.assertEqual(set(outputs), set(migration.PINS))
        for name, data in outputs.items():
            self.assertNotEqual(migration.sha(data), migration.PINS[name])
            self.assertEqual(receipt['files'][name]['after'], migration.sha(data))

    def test_wrong_hash_rejected(self):
        for name in migration.PINS:
            with self.subTest(name=name), self.assertRaises(ValueError):
                migration.transform(name, (SOURCE / name).read_bytes() + b'\n')

    def test_nonunique_anchor_rejected(self):
        for text in ['', 'x x']:
            with self.assertRaises(ValueError):
                migration.replace(text, 'x', 'y')

    def test_emit_read_only_source_and_new_output(self):
        before = {name: (SOURCE / name).stat().st_mtime_ns for name in migration.PINS}
        out = self.root / 'overlay'
        receipt = migration.emit(SOURCE, out)
        self.assertEqual(json.loads((out / 'receipt.json').read_text()), receipt)
        self.assertEqual((out / 'generated-outputs.patch').read_text().count('--- a/'), 9)
        self.assertEqual(before, {name: (SOURCE / name).stat().st_mtime_ns for name in migration.PINS})
        with self.assertRaises(ValueError):
            migration.emit(SOURCE, out)

    def test_no_overlay_inside_source(self):
        with self.assertRaises(ValueError):
            migration.emit(SOURCE, SOURCE / 'forbidden-overlay')

    def test_linked_source_rejected(self):
        linked = self.root / 'link'
        linked.symlink_to(SOURCE)
        with self.assertRaises(ValueError):
            migration.derive(linked)

    def test_cmake_and_consumers_share_generated_namespace(self):
        outputs, _ = migration.derive(SOURCE)
        cmake = outputs[migration.UI + 'common/mosaic_scene_build.cmake'].decode()
        for name, header in [('settings', 'settings_root_icon_data.h'), ('weather', 'weather_forecast_icon_data.h')]:
            self.assertIn('${out_dir}/loom_icons/' + header, cmake)
            self.assertIn('"loom_icons/' + header + '"', outputs[migration.UI + f'apps/{name}/{name}_app.c'].decode())
        board = outputs[migration.CLAW + 'claw_capabilities/cap_boards/CMakeLists.txt'].decode()
        self.assertIn('${CMAKE_BINARY_DIR}/loom_generated_skills/cap_boards/skills', board)
        self.assertIn('BYPRODUCTS ${CAP_BOARDS_BYPRODUCTS}', board)
        self.assertIn('skill_builder_add_target(cap_boards_generate_skill)', board)


class UiPathTests(Fixture):
    def test_output_in_source_rejected(self):
        ui, module = self.ui()
        with self.assertRaises(RuntimeError):
            module.build_scene(ui / 'apps/ai_create', Path('/fake'), ui / 'generated')

    def test_output_ancestor_rejected(self):
        ui, module = self.ui()
        with self.assertRaises(RuntimeError):
            module.build_scene(ui / 'apps/ai_create', Path('/fake'), self.root)

    def test_linked_output_rejected(self):
        ui, module = self.ui()
        (self.root / 'alias').symlink_to(self.root / 'out')
        with self.assertRaises(RuntimeError):
            module.build_scene(ui / 'apps/ai_create', Path('/fake'), self.root / 'alias')

    def test_linked_source_input_rejected(self):
        ui, module = self.ui()
        (ui / 'linked-input').symlink_to(ui / 'common/mosaic_rgb565_auto.yaml')
        with self.assertRaises(RuntimeError):
            module.build_scene(ui / 'apps/ai_create', Path('/fake'), self.root / 'out')

    def test_linked_output_child_rejected(self):
        ui, module = self.ui()
        out = self.root / 'out'
        out.mkdir()
        (out / 'loom_icons').symlink_to(ui)
        with self.assertRaises(RuntimeError):
            module.build_scene(ui / 'apps/settings', Path('/fake'), out)

    def test_bundle_escape_rejected(self):
        ui, module = self.ui()
        for name in ['../escape', '/escape', '.', '..', '']:
            with self.subTest(name=name), self.assertRaises(RuntimeError):
                module.build_scene(ui / 'apps/settings', Path('/fake'), self.root / 'out', bundle_name=name)

    def test_generator_escape_rejected(self):
        ui, module = self.ui()
        with self.assertRaises(RuntimeError):
            module.build_scene(ui / 'apps/settings', Path('/fake'), self.root / 'out', generator=Path(__file__))

    def test_undeclared_module_rejected(self):
        ui, module = self.ui()
        with self.assertRaises(RuntimeError):
            module.build_scene(ui / 'common', Path('/fake'), self.root / 'out')

    def test_missing_icon_cannot_fall_back_to_source_header(self):
        ui, module = self.ui()
        with patch.object(module, '_build_scene', return_value=self.root / 'fake.gspb'):
            with self.assertRaises(RuntimeError):
                module.build_scene(ui / 'apps/settings', Path('/fake'), self.root / 'out')


class SkillTests(Fixture):
    def test_real_generators_and_packaging_preserve_static_skill(self):
        source, build, components = self.skill_fixture()
        before = snapshot(source)
        self.generate_skills(source, build)
        command([sys.executable, source / 'common/skill_builder/tools/sync_component_skills.py',
                 '--build-dir', build, '--skill-output-dir', build / 'image/skills'], source)
        output = build / 'image/skills'
        for relative in ['board_hardware_info/SKILL.md', 'board_hardware_info/references/board.md',
                         'builtin_lua_modules/SKILL.md', 'builtin_lua_modules/scripts/docs/lua_module_fixture.md',
                         'builtin_lua_modules/scripts/builtin/test/example.lua', 'lua_package_authoring/SKILL.md']:
            self.assertTrue((output / relative).is_file(), relative)
        self.assertEqual((output / 'lua_package_authoring/SKILL.md').read_bytes(),
                         (components['lua_module_builder'] / 'skills/lua_package_authoring/SKILL.md').read_bytes())
        self.assertEqual((build / 'lua/lib/helper.lua').read_text(), 'return {}\n')
        self.assertEqual(snapshot(source), before)
        self.assertEqual(set(json.loads((build / 'skill_builder_manifest.json').read_text())['component_files']),
                         {str(p.relative_to(output)) for p in output.rglob('*') if p.is_file()})

    def skill_sync(self, source):
        path = source / 'common/skill_builder/tools'
        with patch.object(sys, 'path', [str(path), *sys.path]):
            return load(path / 'sync_component_skills.py')

    def test_missing_generated_skill_fails_no_source_fallback(self):
        source, build, components = self.skill_fixture()
        sync = self.skill_sync(source)
        with self.assertRaises(sync.SkillSyncError):
            sync.collect_component_skills(list(components.items()), build)

    def test_only_owned_generated_skill_is_overridden(self):
        source, build, components = self.skill_fixture()
        self.generate_skills(source, build)
        sync = self.skill_sync(source)
        copy_map = sync.collect_component_skills(list(components.items()), build)
        self.assertIn('lua_package_authoring/SKILL.md', copy_map)
        self.assertTrue(copy_map['builtin_lua_modules/SKILL.md'].is_relative_to(build))

    def test_duplicate_unowned_skill_remains_error(self):
        source, build, components = self.skill_fixture()
        self.generate_skills(source, build)
        other = source / 'other'
        shutil.copytree(components['lua_module_builder'] / 'skills', other / 'skills')
        sync = self.skill_sync(source)
        with self.assertRaises(sync.SkillSyncError):
            sync.collect_component_skills([*components.items(), ('other', other)], build)

    def test_generated_symlink_rejected(self):
        source, build, components = self.skill_fixture()
        self.generate_skills(source, build)
        staged = build / 'loom_generated_skills/cap_boards/skills/board_hardware_info'
        (staged / 'escape').symlink_to(source)
        sync = self.skill_sync(source)
        with self.assertRaises(sync.SkillSyncError):
            sync.collect_component_skills(list(components.items()), build)

    def test_generated_unowned_directory_rejected(self):
        source, build, components = self.skill_fixture()
        self.generate_skills(source, build)
        (build / 'loom_generated_skills/cap_boards/skills/unowned').mkdir()
        sync = self.skill_sync(source)
        with self.assertRaises(sync.SkillSyncError):
            sync.collect_component_skills(list(components.items()), build)


class UiGeneratorTests(Fixture):
    def test_all_sixteen_modules_against_writable_official_baseline(self):
        original = self.root / 'baseline'
        shutil.copytree(SOURCE / migration.UI, original, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        baseline = load(original / 'tools/generate_bundle.py')
        ui, migrated = self.ui()
        before = snapshot(ui)
        manifests = sorted(ui.glob('apps/*/app.cmake')) + [ui / 'hub/app.cmake']
        self.assertEqual(len(manifests), 16)
        for manifest in manifests:
            relative = manifest.parent.relative_to(ui)
            name = manifest.parent.name
            reports = []
            products = []
            for root, module, readonly in [(original, baseline, False), (ui, migrated, True)]:
                out = self.root / ('new-' if readonly else 'old-') / name
                events = []

                def fake_run(args, **kwargs):
                    args = list(map(str, args))
                    cwd = Path(kwargs['cwd'])
                    if args[0] != '/fake-gspc':
                        argv = args
                        if readonly:
                            policy = '(version 1)(allow default)(deny network*)(deny file-write* (subpath ' + json.dumps(str(ui)) + '))'
                            argv = ['/usr/bin/sandbox-exec', '-p', policy, *argv]
                        # Execute the unmodified official Python generators.
                        return REAL_RUN(argv, **kwargs, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=25)
                    active_ui = next(p for p in [cwd, *cwd.parents] if (p / 'tools/generate_bundle.py').is_file())

                    def normalized(data):
                        return json.loads(json.dumps(data).replace(str(active_ui), '$UI').replace(str(out), '$OUT'))

                    verb = args[1]
                    dest = Path(args[args.index('-o') + 1])
                    if verb == 'build':
                        scene = cwd / args[2]
                        data = json.loads(scene.read_text())
                        events.append((verb, scene.name, normalized(data)))
                        stem = scene.stem.removesuffix('_480')
                        dest.mkdir(exist_ok=True)
                        for ext in ['.gsb', '.grb', '_font0.gfb', '_binds.h', '_actions.h', '_objects.h', '_templates.h']:
                            (dest / (stem + ext)).write_bytes(b'fake GSP artifact, NOT a compiler result\n')
                    elif verb == 'pack':
                        scenes = [Path(p) for p in args[2:args.index('--profile')]]
                        events.append((verb, [p.name for p in scenes], [normalized(json.loads(p.read_text())) for p in scenes]))
                        generated = Path(args[args.index('--gen-dir') + 1])
                        generated.mkdir(parents=True)
                        for scene in module.WELCOME_SCENES:
                            for suffix in ['actions', 'binds', 'objects']:
                                (generated / f'{scene}_{suffix}.h').write_text('fake header\n')
                        dest.write_bytes(b'fake welcome bundle\n')
                    elif verb == 'bundle':
                        inputs = [Path(p) for p in args[4:]]
                        self.assertTrue(all(p.is_file() for p in inputs), inputs)
                        events.append((verb, [p.name for p in inputs]))
                        dest.write_bytes(b'fake bundle\n')
                    else:
                        self.fail('unexpected GSP command ' + verb)
                    return subprocess.CompletedProcess(args, 0)

                with patch.object(module.subprocess, 'run', side_effect=fake_run):
                    module.build_scene(root / relative, Path('/fake-gspc'), out)
                reports.append(events)
                products.append({p.name: p.read_bytes() for p in out.glob('*') if p.is_file()})
                if readonly and name in ['settings', 'weather']:
                    header = 'settings_root_icon_data.h' if name == 'settings' else 'weather_forecast_icon_data.h'
                    self.assertEqual((out / 'loom_icons' / header).read_bytes(), (original / relative / header).read_bytes())
                self.assertFalse(any(out.glob('loom-ui-*')))
            self.assertEqual(reports[0], reports[1], name)
            self.assertEqual(products[0], products[1], name)
            self.assertEqual(snapshot(ui), before)
            print('REAL_GENERATOR_PARITY ' + name + ' PASS; GSPC_STUB_ONLY', flush=True)


if __name__ == '__main__':
    unittest.main(verbosity=2)
