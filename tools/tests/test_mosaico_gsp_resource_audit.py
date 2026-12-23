from pathlib import Path
import json
import tempfile
import unittest
from tools.mosaico_gsp_resource_audit import resources, digest


class ResourceAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='loom-gsp-audit-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        (self.root / 'font.ttf').write_bytes(b'font fixture only')
        (self.root / 'image.png').write_bytes(b'image fixture only')
        self.scene = self.root / 'scene.json'

    def audit(self, **changes):
        value = dict(font='font.ttf', objects=[dict(image='image.png')])
        value.update(changes)
        self.scene.write_text(json.dumps(value))
        return resources(self.scene, self.root, self.root)

    def test_all_references_and_exact_content(self):
        r = self.audit()
        self.assertEqual([v['kind'] for v in r['references']], ['font', 'image'])
        self.assertEqual(r['references'][0]['sha256'], digest(self.root / 'font.ttf'))

    def test_missing_font(self):
        with self.assertRaises(ValueError): self.audit(font='missing.ttf')

    def test_missing_image(self):
        with self.assertRaises(ValueError): self.audit(objects=[dict(image='missing.png')])

    def test_empty_reference(self):
        with self.assertRaises(ValueError): self.audit(font='')

    def test_directory_reference(self):
        with self.assertRaises(ValueError): self.audit(font='.')

    def test_empty_file(self):
        (self.root / 'font.ttf').write_bytes(b'')
        with self.assertRaises(ValueError): self.audit()

    def test_linked_reference(self):
        (self.root / 'link.ttf').symlink_to(self.root / 'font.ttf')
        with self.assertRaises(ValueError): self.audit(font='link.ttf')

    def test_escape(self):
        with self.assertRaises(ValueError): self.audit(font=str(Path(__file__).resolve()))

    def test_no_font(self):
        self.scene.write_text('{"objects": []}')
        with self.assertRaises(ValueError): resources(self.scene, self.root, self.root)

    def test_relative_parent_inside_root(self):
        child = self.root / 'child'
        child.mkdir()
        self.scene.write_text('{"font": "../font.ttf"}')
        self.assertEqual(len(resources(self.scene, child, self.root)['references']), 1)
