from pathlib import Path
import json
import tempfile
import unittest
from tools.mosaico_fixture_evidence import capture, difference, inventory


class FixtureEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='loom-fixture-evidence-')
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        self.source = self.base / 'source'; self.source.mkdir()
        (self.source / 'empty').mkdir()
        (self.source / 'data').write_bytes(b'one\n')
        self.a, self.b = self.base / 'first', self.base / 'next'

    def test_full_capture_content_and_directory(self):
        entries = capture(self.source, self.a)
        self.assertEqual(entries['empty'], dict(type='directory'))
        self.assertEqual((self.a / 'files/data').read_bytes(), b'one\n')
        self.assertEqual(entries, inventory(self.a / 'files'))

    def test_source_unchanged(self):
        before = inventory(self.source); capture(self.source, self.a)
        self.assertEqual(before, inventory(self.source))

    def test_equal(self):
        capture(self.source, self.a); capture(self.source, self.b)
        self.assertTrue(difference(self.a, self.b)['equal'])

    def test_added(self):
        capture(self.source, self.a); (self.source / 'new').write_bytes(b'x'); capture(self.source, self.b)
        self.assertEqual(difference(self.a, self.b)['added'], ['new'])

    def test_removed(self):
        capture(self.source, self.a); (self.source / 'data').unlink(); capture(self.source, self.b)
        self.assertEqual(difference(self.a, self.b)['removed'], ['data'])

    def test_text_difference(self):
        capture(self.source, self.a); (self.source / 'data').write_bytes(b'two\n'); capture(self.source, self.b)
        c = difference(self.a, self.b)['changed'][0]
        self.assertEqual(c['path'], 'data'); self.assertEqual(c['changed_bytes'], 3)
        self.assertIn('-one', c['text_diff']); self.assertIn('+two', c['text_diff'])

    def test_binary_difference(self):
        (self.source / 'data').write_bytes(b'\x00ab'); capture(self.source, self.a)
        (self.source / 'data').write_bytes(b'\x00acD'); capture(self.source, self.b)
        c = difference(self.a, self.b)['changed'][0]
        self.assertTrue(c['binary']); self.assertEqual(c['first_offsets'], [2, 3])

    def test_type_change(self):
        capture(self.source, self.a); (self.source / 'data').unlink(); (self.source / 'data').mkdir()
        capture(self.source, self.b)
        self.assertEqual(difference(self.a, self.b)['changed'][0]['after']['type'], 'directory')

    def test_no_overwrite(self):
        capture(self.source, self.a)
        with self.assertRaises(ValueError): capture(self.source, self.a)

    def test_no_nested_snapshot(self):
        with self.assertRaises(ValueError): capture(self.source, self.source / 'snapshot')

    def test_no_ancestor_snapshot(self):
        with self.assertRaises(ValueError): capture(self.source, self.base)

    def test_relative_root(self):
        with self.assertRaises(ValueError): inventory(Path('.'))

    def test_missing_root(self):
        with self.assertRaises(ValueError): inventory(self.base / 'missing')

    def test_linked_file(self):
        (self.source / 'alias').symlink_to(self.source / 'data')
        with self.assertRaises(ValueError): capture(self.source, self.a)

    def test_linked_directory(self):
        (self.source / 'alias').symlink_to(self.source / 'empty')
        with self.assertRaises(ValueError): inventory(self.source)

    def test_linked_root(self):
        p = self.base / 'alias'; p.symlink_to(self.source)
        with self.assertRaises(ValueError): inventory(p)

    def test_tampered_snapshot(self):
        capture(self.source, self.a); capture(self.source, self.b)
        (self.a / 'files/data').write_bytes(b'changed')
        with self.assertRaises(ValueError): difference(self.a, self.b)

    def test_unexpected_snapshot_file(self):
        capture(self.source, self.a); capture(self.source, self.b)
        (self.b / 'files/unexpected').write_bytes(b'x')
        with self.assertRaises(ValueError): difference(self.a, self.b)

    def test_manifest_traversal(self):
        capture(self.source, self.a); capture(self.source, self.b)
        m = self.a / 'manifest.json'; value = json.loads(m.read_text())
        value['entries']['../escape'] = dict(type='file', bytes=1, sha256='bad')
        m.write_text(json.dumps(value))
        with self.assertRaises(ValueError): difference(self.a, self.b)

    def test_empty_file_preserved(self):
        (self.source / 'data').write_bytes(b''); capture(self.source, self.a)
        self.assertEqual((self.a / 'files/data').stat().st_size, 0)
