"""Stable-font policy fixtures only; real GSP/CMake acceptance is a separate gate."""
import json
from pathlib import Path
import shutil
import tempfile
import types
import unittest

from tools import mosaico_generated_outputs as legacy
from tools import mosaico_generated_outputs_v2 as migration
from tools.tests.test_mosaico_generated_outputs import SOURCE, snapshot


class StableFonts(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='loom-font-policy-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.source = self.root / 'original-ui'
        self.staged = self.root / 'loom-ui-unique' / 'ui'
        self.cwd = self.staged / 'apps/weather/scene'
        self.cwd.mkdir(parents=True)
        self.relative = Path('common/fonts/DejaVuSans.ttf')
        for root in (self.source, self.staged):
            path = root / self.relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'font-content-SHA-fixture')
        self.font = self.staged / self.relative
        self.scene = self.cwd / 'weather_480.json'
        self.scene.write_text(json.dumps({'font': str(self.font), 'unrelated': [1, True, '文字']}))
        self.builder = types.ModuleType('stable_font_fixture')
        self.builder.__file__ = str(self.source / 'tools/generate_bundle.py')
        text = migration.transform(migration.UI + 'tools/generate_bundle.py',
                                   (SOURCE / migration.UI / 'tools/generate_bundle.py').read_bytes())
        exec(compile(text, self.builder.__file__, 'exec'), self.builder.__dict__)

    def normalize(self, scene=None, **kwargs):
        return self.builder._loom_stable_fonts(scene or self.scene,
            kwargs.pop('cwd', self.cwd), kwargs.pop('staged', self.staged),
            kwargs.pop('source', self.source), **kwargs)

    def reject(self):
        before = self.scene.read_bytes()
        with self.assertRaises(RuntimeError):
            self.normalize()
        self.assertEqual(self.scene.read_bytes(), before)

    def test_absolute_font_becomes_precise_relative(self):
        receipt = self.normalize()
        self.assertEqual(json.loads(self.scene.read_text())['font'], '../../../common/fonts/DejaVuSans.ttf')
        self.assertEqual(receipt[0]['sha256'], migration.sha(self.font.read_bytes()))
        self.assertEqual(receipt[0]['relative'], self.relative.as_posix())

    def test_unrelated_semantics_preserved(self):
        before = json.loads(self.scene.read_text())
        self.normalize()
        after = json.loads(self.scene.read_text())
        del before['font'], after['font']
        self.assertEqual(before, after)

    def test_random_workspace_does_not_change_json(self):
        self.normalize()
        other = self.root / 'loom-ui-different' / 'ui'
        shutil.copytree(self.staged, other)
        scene = other / self.scene.relative_to(self.staged)
        scene.write_text(json.dumps({'font': str(other / self.relative), 'unrelated': [1, True, '文字']}))
        self.normalize(scene, staged=other, cwd=other / self.cwd.relative_to(self.staged))
        self.assertEqual(scene.read_bytes(), self.scene.read_bytes())

    def test_already_stable_json_is_byte_identical(self):
        self.normalize()
        before = self.scene.read_bytes()
        self.normalize()
        self.assertEqual(before, self.scene.read_bytes())

    def test_nested_fonts_and_lists_verified(self):
        self.scene.write_text(json.dumps({'items': [{'font': str(self.font)}, {'font': str(self.font)}]}))
        self.assertEqual(len(self.normalize()), 2)

    def test_normal_relative_parent_paths_inside_root_allowed(self):
        self.scene.write_text('{"font":"../../../common/fonts/DejaVuSans.ttf"}')
        before = self.scene.read_bytes()
        self.normalize()
        self.assertEqual(before, self.scene.read_bytes())

    def test_outside_absolute_font_rejected(self):
        self.scene.write_text(json.dumps({'font': str(self.source / self.relative)}))
        self.reject()

    def test_outside_relative_font_rejected(self):
        self.scene.write_text(json.dumps({'font': '../../../../../../outside.ttf'}))
        self.reject()

    def test_linked_font_rejected(self):
        self.font.unlink()
        self.font.symlink_to(self.source / self.relative)
        self.reject()

    def test_linked_parent_rejected(self):
        alias = self.staged / 'alias'
        alias.symlink_to(self.font.parent, target_is_directory=True)
        self.scene.write_text(json.dumps({'font': str(alias / self.font.name)}))
        self.reject()

    def test_link_dotdot_lexical_path_rejected(self):
        alias = self.font.parent / 'alias'
        alias.symlink_to(self.font.parent, target_is_directory=True)
        self.scene.write_text(json.dumps({'font': str(alias / '..' / self.font.name)}))
        self.reject()

    def test_missing_font_rejected(self):
        self.font.unlink()
        self.reject()

    def test_empty_staged_font_rejected(self):
        self.font.write_bytes(b'')
        self.reject()

    def test_staged_font_content_change_rejected(self):
        self.font.write_bytes(b'changed-font')
        self.reject()

    def test_missing_original_rejected(self):
        (self.source / self.relative).unlink()
        self.reject()

    def test_empty_original_rejected(self):
        (self.source / self.relative).write_bytes(b'')
        self.reject()

    def test_original_symlink_rejected(self):
        original = self.source / self.relative
        original.unlink()
        original.symlink_to(self.font)
        self.reject()

    def test_empty_reference_rejected(self):
        self.scene.write_text('{"font":""}')
        self.reject()

    def test_nonstring_font_rejected(self):
        self.scene.write_text('{"font":{}}')
        self.reject()

    def test_no_font_rejected(self):
        self.scene.write_text('{"objects":[]}')
        self.reject()

    def test_late_failure_does_not_partly_rewrite(self):
        self.scene.write_text(json.dumps({'font': str(self.font), 'later': {'font': 'missing.ttf'}}))
        self.reject()

    def test_linked_json_rejected(self):
        other = self.cwd / 'real.json'
        self.scene.rename(other)
        self.scene.symlink_to(other)
        self.reject()

    def test_outside_json_rejected(self):
        other = self.root / 'external.json'
        shutil.copyfile(self.scene, other)
        with self.assertRaises(RuntimeError):
            self.normalize(other)

    def test_exact_welcome_prepared_root_allowed(self):
        prepared = self.root / 'mosaic-one' / 'prepared'
        prepared.mkdir(parents=True)
        scene = prepared / 'welcome.json'
        shutil.copyfile(self.scene, scene)
        self.assertEqual(len(self.normalize(scene, prepared_root=prepared)), 1)

    def test_different_prepared_root_rejected(self):
        prepared = self.root / 'prepared'
        prepared.mkdir()
        other = self.root / 'external.json'
        shutil.copyfile(self.scene, other)
        with self.assertRaises(RuntimeError):
            self.normalize(other, prepared_root=prepared)

    def test_original_root_cannot_be_staged(self):
        with self.assertRaises(RuntimeError):
            self.normalize(source=self.staged)

    def test_cwd_outside_staging_rejected(self):
        with self.assertRaises(RuntimeError):
            self.normalize(cwd=self.root)

    def test_source_and_font_content_unchanged(self):
        before, content = snapshot(self.source), self.font.read_bytes()
        self.normalize()
        self.assertEqual(snapshot(self.source), before)
        self.assertEqual(content, self.font.read_bytes())


class Overlay(unittest.TestCase):
    def test_exact_nine_sources_only_builder_differs_from_v1(self):
        outputs, receipt = migration.derive(SOURCE)
        old, _ = legacy.derive(SOURCE)
        self.assertEqual(set(outputs), set(old))
        self.assertEqual([n for n in outputs if outputs[n] != old[n]], [migration.UI + 'tools/generate_bundle.py'])
        self.assertEqual(receipt['schema'], 2)

    def test_wrong_original_hash_rejected(self):
        name = migration.UI + 'tools/generate_bundle.py'
        with self.assertRaises(ValueError):
            migration.transform(name, (SOURCE / name).read_bytes() + b'\n')

    def test_emit_fresh_external_only(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder).resolve() / 'overlay'
            before = {n: (SOURCE / n).stat().st_mtime_ns for n in migration.PINS}
            receipt = migration.emit(SOURCE, path)
            self.assertEqual(json.loads((path / 'receipt.json').read_text()), receipt)
            self.assertEqual((path / 'generated-outputs.patch').read_text().count('--- a/'), 9)
            with self.assertRaises(ValueError):
                migration.emit(SOURCE, path)
            self.assertEqual(before, {n: (SOURCE / n).stat().st_mtime_ns for n in migration.PINS})

    def test_emit_inside_source_rejected(self):
        with self.assertRaises(ValueError):
            migration.emit(SOURCE, SOURCE / 'forbidden-font-overlay')

    def test_linked_source_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder).resolve() / 'link'
            path.symlink_to(SOURCE)
            with self.assertRaises(ValueError):
                migration.derive(path)


if __name__ == '__main__':
    unittest.main(verbosity=2)
