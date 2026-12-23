"""59 preserved contracts against v3 plus seven JSON-parent/pack regressions."""
from pathlib import Path
import hashlib

here = Path(__file__).resolve().parent
for filename, expected, old, new in [
    ('test_mosaico_generated_outputs_v2.py', 'b0af3e5a8507ed9e913bcab132e5ec99deab5d4955d2627efbb5eb3e24219213',
     'from tools import mosaico_generated_outputs_v2 as migration',
     'from tools import mosaico_generated_outputs_v3 as migration'),
    ('test_mosaico_gsp_resource_audit_v2.py', '40d80469e63b11f4a5b9b033a565bc14f1ee2c921b7d8b6a3d88bff1358fa39c',
     'from tools.mosaico_gsp_resource_audit_v2 import resources, digest',
     'from tools.mosaico_gsp_resource_audit_v3 import resources, digest'),
]:
    source = (here / filename).read_bytes()
    assert hashlib.sha256(source).hexdigest() == expected
    text = source.decode();assert text.count(old) == 1
    # Keep every frozen contract; only change the implementation under test.
    text = text.replace(old, new)
    if filename == 'test_mosaico_generated_outputs_v2.py':
        assert text.count("self.assertEqual(receipt['schema'], 2)") == 1
        text = text.replace("self.assertEqual(receipt['schema'], 2)", "self.assertEqual(receipt['schema'], 3)")
    exec(compile(text, str(here / filename) + '::v3_contracts', 'exec'))


class PreparedFonts(unittest.TestCase):
    setUp = StableFonts.setUp
    normalize = StableFonts.normalize

    def prepared(self):
        directory = self.cwd / 'loom_prepared'
        directory.mkdir()
        scene = directory / 'welcome.json'
        shutil.copyfile(self.scene, scene)
        return scene

    def test_reference_relative_to_json_not_cwd(self):
        scene = self.prepared()
        self.normalize(scene)
        self.assertEqual(json.loads(scene.read_text())['font'], '../../../../common/fonts/DejaVuSans.ttf')

    def test_existing_relative_input_uses_json_parent(self):
        scene = self.prepared()
        scene.write_text('{"font":"../../../../common/fonts/DejaVuSans.ttf"}')
        self.assertEqual(len(self.normalize(scene)), 1)

    def test_prepared_json_stable_across_random_roots(self):
        scene = self.prepared()
        self.normalize(scene)
        other = self.root / 'loom-ui-different' / 'ui'
        shutil.copytree(self.staged, other)
        second = other / scene.relative_to(self.staged)
        second.write_text(self.scene.read_text().replace(str(self.staged), str(other)))
        self.normalize(second, cwd=other / self.cwd.relative_to(self.staged), staged=other)
        self.assertEqual(scene.read_bytes(), second.read_bytes())

    def test_real_pack_inputs_stay_inside_disposable_ui(self):
        name = migration.UI + 'tools/generate_bundle.py'
        text = migration.transform(name, (SOURCE / name).read_bytes()).decode()
        self.assertIn('prepared = scene_dir / "loom_prepared"', text)
        self.assertNotIn('prepared = out / "prepared"', text)


class AuditJsonBasis(unittest.TestCase):
    setUp = ResourceAuditV2Tests.setUp

    def nested(self):
        folder = self.cwd / 'loom_prepared';folder.mkdir()
        scene = folder / 'welcome.json'
        self.value['font'] = '../../../../font.ttf'
        scene.write_text(json.dumps(self.value))
        return scene

    def test_nested_font_uses_json_parent(self):
        scene = self.nested()
        result = resources(scene, self.cwd, self.root, self.generated, expected_generated_root=self.generated)
        self.assertEqual(result['references'][0]['sha256'], digest(self.root / 'font.ttf'))

    def test_nested_escape_still_rejected(self):
        scene = self.nested()
        self.value['font'] = str(Path(__file__).resolve())
        scene.write_text(json.dumps(self.value))
        with self.assertRaises(ValueError):
            resources(scene, self.cwd, self.root, self.generated, expected_generated_root=self.generated)

    def test_link_dotdot_path_rejected_before_normalization(self):
        alias = self.root / 'alias';alias.symlink_to(self.root)
        self.value['font'] = str(alias / '..' / 'font.ttf')
        self.scene.write_text(json.dumps(self.value))
        with self.assertRaises(ValueError):
            resources(self.scene, self.cwd, self.root, self.generated, expected_generated_root=self.generated)
