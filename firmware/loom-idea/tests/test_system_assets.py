"""Build/host tests of the actual read-only provider, no Lua or device I/O."""
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]
COMPONENT = PROJECT / 'profiles/display/components/loom_system_assets'
sys.path.insert(0, str(PROJECT / 'tools'))
import pack_runtime


class SystemAssetsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix='loom-system-assets-')
        cls.addClassCleanup(tmp.cleanup)
        cls.work = Path(tmp.name).resolve()
        cls.stage = cls.work / 'stage'
        pack_runtime.copy_to(cls.stage, pack_runtime.ROOT, pack_runtime.collect())
        cls.generated = cls.work / 'generated'
        cls.report = pack_runtime.generate_embedded(cls.stage, cls.generated)
        cls.binary = cls.work / 'system-assets-test'
        compile_result = subprocess.run([
            '/usr/bin/clang', '-std=c11', '-Wall', '-Wextra', '-Werror', '-g',
            '-fsanitize=address,undefined',
            '-I' + str(COMPONENT / 'include'), '-I' + str(COMPONENT),
            '-I' + str(cls.generated), str(COMPONENT / 'loom_system_assets.c'),
            str(PROJECT / 'tests/test_system_assets.c'), '-o', str(cls.binary),
        ], capture_output=True, text=True, timeout=30)
        if compile_result.returncode:
            raise AssertionError(compile_result.stderr)

    def _run(self, expected, *args):
        result = subprocess.run([str(self.binary), *args], cwd=self.stage,
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        self.assertEqual(result.stdout, 'PASS ' + expected + '\n')

    def test_all_files_exact_including_bom_and_crlf(self):
        self._run('70 files 314987 bytes', 'all', *self.report['files'])

    def test_other_roots_and_noncanonical_paths_never_hash(self):
        self._run('denied', 'denied')

    def test_bad_integrity_does_not_release_bytes(self):
        self._run('failures', 'failures')

    def test_asset_names_are_stable_and_readable(self):
        self._run('names', 'names')

    def test_returned_bytes_are_const(self):
        result = subprocess.run([
            '/usr/bin/clang', '-std=c11', '-fsyntax-only', '-x', 'c',
            '-I' + str(COMPONENT / 'include'), '-',
        ], input='#include "loom_system_assets.h"\n'
                 'void try_write(loom_system_view_t v) { v.data[0] = 1; }\n',
           capture_output=True, text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertRegex(result.stderr, 'const-qualified|read-only variable')

    def test_repeat_is_exact_and_does_not_overwrite_modified_header(self):
        out = self.work / 'repeat'
        self.assertEqual(pack_runtime.generate_embedded(self.stage, out), self.report)
        self.assertEqual(pack_runtime.generate_embedded(self.stage, out), self.report)
        header = out / 'loom_system_assets_generated.h'
        self.assertEqual(hashlib.sha256(header.read_bytes()).hexdigest(), self.report['header_sha256'])
        header.write_bytes(b'changed')
        with self.assertRaisesRegex(FileExistsError, 'Refusing changed generated SYSTEM asset'):
            pack_runtime.generate_embedded(self.stage, out)
        self.assertEqual(header.read_bytes(), b'changed')

    def test_tampered_stage_will_not_generate_header(self):
        stage = self.work / 'tampered'
        pack_runtime.copy_to(stage, pack_runtime.ROOT, pack_runtime.collect())
        (stage / 'ui/launcher.lua').write_bytes(b'changed')
        out = self.work / 'must-not-exist'
        with self.assertRaisesRegex(ValueError, 'Staged SYSTEM asset changed'):
            pack_runtime.generate_embedded(stage, out)
        self.assertFalse(out.exists())


if __name__ == '__main__':
    unittest.main()
