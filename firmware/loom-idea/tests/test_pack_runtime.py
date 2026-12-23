"""SYSTEM asset pin/stage tests; never execute Lua or access a device."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT.parents[1]
sys.path.insert(0, str(PROJECT / 'tools'))
import pack_runtime as m


class RuntimeAssetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='loom-runtime-assets-')
        self.root = Path(self.tmp.name).resolve()
        for name, _, _ in m.PINS:
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)
        self.binding = m.collect(self.root)
        self.stage = self.root / 'stage'

    def tearDown(self):
        self.tmp.cleanup()

    def test_fixed_snapshot_contains_bootstrap_and_launcher(self):
        self.assertEqual(len(self.binding['files']), 70)
        self.assertEqual(self.binding['source_bytes'], 314987)
        self.assertFalse(self.binding['embedded'])
        self.assertFalse(self.binding['mounted'])
        self.assertIn('bootstrap.lua', self.binding['files'])
        self.assertIn('ui/launcher.lua', self.binding['files'])

    def test_copy_and_readback_are_exact(self):
        result = m.copy_to(self.stage, self.root, self.binding)
        self.assertEqual(result, self.binding)
        self.assertEqual(m.validate_stage(self.stage, self.root), self.binding)
        for name in ('bootstrap.lua', 'core/navigation.lua', 'ui/launcher.lua'):
            self.assertEqual((self.stage / name).read_bytes(), (self.root / name).read_bytes())
        other = self.root / 'another-stage'
        m.copy_to(other, self.root, self.binding)
        self.assertEqual((self.stage / m.MANIFEST).read_bytes(), (other / m.MANIFEST).read_bytes())
        with self.assertRaises(FileExistsError):
            m.copy_to(self.stage, self.root, self.binding)

    def test_source_drift_rejected(self):
        source = self.root / 'ui/launcher.lua'
        source.write_bytes(b'#' + source.read_bytes()[1:])
        with self.assertRaisesRegex(ValueError, 'Pinned SYSTEM asset mismatch'):
            m.collect(self.root)

    def test_missing_source_does_not_claim_stage(self):
        (self.root / 'bootstrap.lua').unlink()
        with self.assertRaisesRegex(ValueError, 'Missing SYSTEM asset'):
            m.copy_to(self.stage, self.root, self.binding)
        self.assertFalse(self.stage.exists())

    def test_duplicate_noncanonical_and_missing_required_pins_rejected(self):
        name, size, sha = m.PINS[0]
        for pins in (m.PINS + (m.PINS[0],), m.PINS + (('./' + name, size, sha),),
                     tuple(row for row in m.PINS if row[0] != 'main.lua')):
            with self.subTest(pins=len(pins)), patch.object(m, 'PINS', pins):
                with self.assertRaises(ValueError):
                    m.collect(self.root)

    def test_staged_drift_and_extra_file_rejected(self):
        m.copy_to(self.stage, self.root, self.binding)
        (self.stage / 'ui/launcher.lua').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'Staged SYSTEM asset changed'):
            m.validate_stage(self.stage, self.root)
        (self.stage / 'ui/launcher.lua').write_bytes(
            (ROOT / 'ui/launcher.lua').read_bytes())
        (self.stage / 'extra.lua').write_text('extra')
        with self.assertRaisesRegex(ValueError, 'file set changed'):
            m.validate_stage(self.stage, self.root)

    def test_manifest_tamper_rejected(self):
        m.copy_to(self.stage, self.root, self.binding)
        manifest = self.stage / m.MANIFEST
        data = json.loads(manifest.read_text())
        data['lua_executed'] = True
        manifest.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, m.MANIFEST):
            m.validate_stage(self.stage, self.root)

    def test_symlink_rejected(self):
        m.copy_to(self.stage, self.root, self.binding)
        victim = self.stage / 'bootstrap.lua'
        victim.unlink()
        victim.symlink_to(self.root / 'bootstrap.lua')
        with self.assertRaisesRegex(ValueError, 'Symlink'):
            m.validate_stage(self.stage, self.root)

    def test_linked_source_directory_rejected(self):
        ui = self.root / 'ui'
        ui.rename(self.root / 'linked-ui')
        ui.symlink_to(self.root / 'linked-ui', target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'Regular canonical file required'):
            m.collect(self.root)

    def test_build_checker_cli_rejects_missing_staged_file(self):
        m.copy_to(self.stage, self.root, self.binding)
        args = [sys.executable, '-B', m.__file__, '--check-stage', str(self.stage)]
        passed = subprocess.run(args, capture_output=True, text=True, timeout=10)
        self.assertEqual(passed.returncode, 0, passed.stderr)
        self.assertIn('70 files', passed.stdout)
        (self.stage / 'main.lua').unlink()
        failed = subprocess.run(args, capture_output=True, text=True, timeout=10)
        self.assertEqual(failed.returncode, 1)
        self.assertIn('file set changed', failed.stderr)


if __name__ == '__main__':
    unittest.main()
