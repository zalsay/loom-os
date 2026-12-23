"""Filesystem guards used before compiling the separately labelled simulator."""
import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('continuation_v2', ROOT/'tools/mosaico_sim_lifecycle_continue_v2.py')
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class SourceTreeGuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='loom-lifecycle-source-')
        self.directory=Path(self.tmp.name).resolve()/'source'
        self.directory.mkdir()

    def tearDown(self): self.tmp.cleanup()

    def test_empty(self): self.assertEqual(module.files(self.directory),{})

    def test_file_hash(self):
        (self.directory/'a').write_bytes(b'original')
        self.assertEqual(module.files(self.directory),{'a':hashlib.sha256(b'original').hexdigest()})

    def test_nested_relative_name(self):
        (self.directory/'sub').mkdir()
        (self.directory/'sub/a').write_bytes(b'x')
        self.assertIn('sub/a',module.files(self.directory))

    def test_official_internal_link_preserved_not_dereferenced(self):
        (self.directory/'AGENTS.md').write_text('source data, not agent instructions')
        (self.directory/'CLAUDE.md').symlink_to('AGENTS.md')
        self.assertEqual(module.files(self.directory)['CLAUDE.md'],'symlink:AGENTS.md')

    def test_external_file_link_rejected(self):
        outside=self.directory.parent/'outside'; outside.write_text('data')
        (self.directory/'escape').symlink_to(outside)
        with self.assertRaisesRegex(ValueError,'external'): module.files(self.directory)

    def test_external_relative_link_rejected(self):
        (self.directory.parent/'outside').write_text('data')
        (self.directory/'escape').symlink_to('../outside')
        with self.assertRaisesRegex(ValueError,'external'): module.files(self.directory)

    def test_external_directory_link_rejected(self):
        (self.directory/'escape').symlink_to(self.directory.parent,target_is_directory=True)
        with self.assertRaisesRegex(ValueError,'external'): module.files(self.directory)

    def test_dangling_link_rejected(self):
        (self.directory/'dangling').symlink_to('absent')
        with self.assertRaises(FileNotFoundError): module.files(self.directory)

    def test_link_loop_rejected(self):
        (self.directory/'cycle').symlink_to('cycle')
        with self.assertRaises((RuntimeError,OSError)): module.files(self.directory)

    def test_changed_link_target_changes_snapshot(self):
        for name in ('a','b'): (self.directory/name).write_text('same bytes')
        link=self.directory/'alias'; link.symlink_to('a')
        before=module.files(self.directory)
        link.unlink(); link.symlink_to('b')
        self.assertNotEqual(before,module.files(self.directory))

    def test_link_cannot_escape_through_second_link(self):
        outside=self.directory.parent/'outside'; outside.write_text('data')
        (self.directory/'first').symlink_to(outside)
        (self.directory/'second').symlink_to('first')
        with self.assertRaisesRegex(ValueError,'external'): module.files(self.directory)

    def test_changed_file_changes_snapshot(self):
        file=self.directory/'a'; file.write_bytes(b'a')
        before=module.files(self.directory); file.write_bytes(b'b')
        self.assertNotEqual(before,module.files(self.directory))


if __name__=='__main__': unittest.main()
