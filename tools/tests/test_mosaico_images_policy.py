"""Real sibling OS-sandbox fixtures; never touch the configured firmware tree."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from tools.mosaico_images_policy import profile


class ImagesPolicyTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='loom-images-policy-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.source = self.root / 'source'; self.source.mkdir()
        self.build = self.source / 'build'; self.build.mkdir()
        self.old = self.root / 'old'; self.old.mkdir()
        self.file = self.source / 'code.c'; self.file.write_text('source')
        self.config = self.build / 'build.ninja'; self.config.write_text('configuration')
        self.oldfile = self.old / 'sdk.c'; self.oldfile.write_text('sdk')
        self.policy = profile(self.source, [self.old], [self.config])

    def execute(self, code):
        return subprocess.run(['/usr/bin/sandbox-exec', '-p', self.policy,
                               sys.executable, '-c', 'from pathlib import Path; ' + code],
                              capture_output=True, text=True, timeout=10)

    def denied(self, code):
        result = self.execute(code)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('Operation not permitted', result.stderr)
        self.assertEqual(self.file.read_text(), 'source')
        self.assertEqual(self.config.read_text(), 'configuration')
        self.assertEqual(self.oldfile.read_text(), 'sdk')

    def test_build_output_writable(self):
        output = self.build / 'objects' / 'code.o'
        result = self.execute(f'Path({str(output.parent)!r}).mkdir(); Path({str(output)!r}).write_text("object")')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(output.read_text(), 'object')

    def test_source_overwrite_denied(self):
        self.denied(f'Path({str(self.file)!r}).write_text("changed")')

    def test_source_creation_denied(self):
        self.denied(f'Path({str(self.source / "new.c")!r}).write_text("new")')

    def test_source_directory_creation_denied(self):
        self.denied(f'Path({str(self.source / "new")!r}).mkdir()')

    def test_source_rename_denied(self):
        self.denied(f'Path({str(self.file)!r}).rename({str(self.build / "moved.c")!r})')

    def test_source_unlink_denied(self):
        self.denied(f'Path({str(self.file)!r}).unlink()')

    def test_sdk_overwrite_denied(self):
        self.denied(f'Path({str(self.oldfile)!r}).write_text("changed")')

    def test_static_build_overwrite_denied(self):
        self.denied(f'Path({str(self.config)!r}).write_text("changed")')

    def test_static_build_rename_denied(self):
        self.denied(f'Path({str(self.config)!r}).rename({str(self.build / "other.ninja")!r})')

    def test_absent_sdkconfig_old_creation_denied(self):
        target = self.source / 'sdkconfig.old'
        self.denied(f'Path({str(target)!r}).write_text("must remain absent")')
        self.assertFalse(target.exists())

    def test_linked_candidate_rejected(self):
        linked = self.root / 'linked'; linked.symlink_to(self.source, target_is_directory=True)
        with self.assertRaises(ValueError): profile(linked, [self.old], [self.config])

    def test_linked_build_rejected(self):
        other = self.root / 'other'; other.mkdir()
        self.config.unlink(); self.build.rmdir(); self.build.symlink_to(other, target_is_directory=True)
        with self.assertRaises(ValueError): profile(self.source, [self.old], [other / 'config'])
