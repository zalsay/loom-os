from pathlib import Path
import json
import tempfile
import unittest
from tools.mosaico_gsp_resource_audit_v2 import resources, digest


class ResourceAuditV2Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='loom-gsp-v2-')
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        self.generated = self.base / 'module-output'
        self.root = self.generated / 'loom-ui-test' / 'ui'
        self.cwd = self.root / 'apps/interact/scene'
        self.cwd.mkdir(parents=True)
        (self.root / 'font.ttf').write_bytes(b'font fixture')
        (self.cwd / 'image.png').write_bytes(b'source image fixture')
        (self.generated / 'rotated_assets').mkdir()
        self.image = self.generated / 'rotated_assets/image_1.png'
        self.image.write_bytes(b'generated image fixture')
        self.scene = self.cwd / 'interact.json'
        self.value = dict(font=str(self.root / 'font.ttf'), objects=[dict(image=str(self.image))])

    def audit(self, **kwargs):
        self.scene.write_text(json.dumps(self.value))
        return resources(kwargs.pop('scene', self.scene), kwargs.pop('cwd', self.cwd),
                         kwargs.pop('root', self.root), kwargs.pop('generated_root', self.generated),
                         expected_generated_root=kwargs.pop('expected', self.generated), **kwargs)

    def test_exact_generated_image_and_source_font_content(self):
        result = self.audit()['references']
        self.assertEqual([v['origin'] for v in result], ['source', 'generated'])
        self.assertEqual(result[1]['sha256'], digest(self.image))
        self.assertEqual(result[1]['relative'], 'rotated_assets/image_1.png')

    def test_source_image(self):
        self.value['objects'][0]['image'] = 'image.png'
        self.assertEqual(self.audit()['references'][1]['origin'], 'source')

    def test_relative_parent_font_in_ui(self):
        self.value['font'] = '../../../font.ttf'
        self.assertEqual(self.audit()['references'][0]['sha256'], digest(self.root / 'font.ttf'))

    def test_missing_generated_image(self):
        self.image.unlink()
        with self.assertRaises(ValueError): self.audit()

    def test_empty_generated_image(self):
        self.image.write_bytes(b'')
        with self.assertRaises(ValueError): self.audit()

    def test_missing_font(self):
        (self.root / 'font.ttf').unlink()
        with self.assertRaises(ValueError): self.audit()

    def test_empty_reference(self):
        self.value['font'] = ''
        with self.assertRaises(ValueError): self.audit()

    def test_non_string_reference(self):
        self.value['objects'][0]['image'] = None
        with self.assertRaises(ValueError): self.audit()

    def test_directory_reference(self):
        self.value['objects'][0]['image'] = str(self.generated / 'rotated_assets')
        with self.assertRaises(ValueError): self.audit()

    def test_generated_font_not_allowed(self):
        self.value['font'] = str(self.image)
        with self.assertRaises(ValueError): self.audit()

    def test_generated_image_outside_owned_assets(self):
        other = self.generated / 'other.png'; other.write_bytes(b'not an owned image')
        self.value['objects'][0]['image'] = str(other)
        with self.assertRaises(ValueError): self.audit()

    def test_sibling_module_escape(self):
        other = self.base / 'other-module/rotated_assets/image.png'
        other.parent.mkdir(parents=True); other.write_bytes(b'other module')
        self.value['objects'][0]['image'] = str(other)
        with self.assertRaises(ValueError): self.audit()

    def test_parent_escape(self):
        self.value['objects'][0]['image'] = str(Path(__file__).resolve())
        with self.assertRaises(ValueError): self.audit()

    def test_linked_generated_file(self):
        link = self.image.with_name('linked.png'); link.symlink_to(self.image)
        self.value['objects'][0]['image'] = str(link)
        with self.assertRaises(ValueError): self.audit()

    def test_linked_generated_directory(self):
        other = self.generated / 'alias'; other.symlink_to(self.generated / 'rotated_assets')
        self.value['objects'][0]['image'] = str(other / self.image.name)
        with self.assertRaises(ValueError): self.audit()

    def test_linked_source_font(self):
        link = self.root / 'linked.ttf'; link.symlink_to(self.root / 'font.ttf')
        self.value['font'] = str(link)
        with self.assertRaises(ValueError): self.audit()

    def test_forged_generated_env(self):
        with self.assertRaises(ValueError): self.audit(generated_root=self.base)

    def test_linked_output_root(self):
        alias = self.base / 'alias'; alias.symlink_to(self.generated)
        with self.assertRaises(ValueError): self.audit(generated_root=alias, expected=alias)

    def test_relative_output_root(self):
        with self.assertRaises(ValueError): self.audit(generated_root=Path('.'))

    def test_noncanonical_output_root(self):
        with self.assertRaises(ValueError): self.audit(generated_root=self.generated / '..' / self.generated.name)

    def test_forged_workspace_ownership(self):
        with self.assertRaises(ValueError): self.audit(root=self.cwd)

    def test_wrong_working_directory(self):
        with self.assertRaises(ValueError): self.audit(cwd=self.base)

    def test_no_font(self):
        self.value.pop('font')
        with self.assertRaises(ValueError): self.audit()

    def test_welcome_prepared_json_in_same_output(self):
        prepared = self.generated / 'mosaic-test/prepared'
        prepared.mkdir(parents=True)
        scene = prepared / 'welcome.json'; scene.write_text(json.dumps(self.value))
        self.assertEqual(len(self.audit(scene=scene)['references']), 2)

    def test_foreign_json(self):
        other = self.base / 'foreign.json'; other.write_text(json.dumps(self.value))
        with self.assertRaises(ValueError): self.audit(scene=other)

    def test_linked_json(self):
        link = self.cwd / 'link.json'; link.symlink_to(self.scene)
        with self.assertRaises(ValueError): self.audit(scene=link)
