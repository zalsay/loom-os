"""Preserve all 24 tests; canonicalize only the macOS temporary fixture root.

The production path guard stays unchanged. The original failed suite is frozen.
"""
import hashlib
from pathlib import Path

_source=Path(__file__).with_name('test_mosaico_guarded_candidate.py')
_text=_source.read_text()
assert hashlib.sha256(_source.read_bytes()).hexdigest()=='b45a4c060b0137cb52497e21390e56c9aa6cccbdc1af212e2bd077c59688a844'
_before='self.root=Path(self.tmp.name);self.path=self.root/c.RECEIPT'
assert _text.count(_before)==1
_text=_text.replace(_before,'self.root=Path(self.tmp.name).resolve();self.path=self.root/c.RECEIPT',1)
exec(compile(_text,str(_source),'exec'))


class CanonicalFixtureTests(unittest.TestCase):
    def test_fixture_root_is_canonical(self):
        fixture=ReceiptTests('test_receipt_rederived')
        fixture.setUp()
        try:
            self.assertEqual(fixture.root,fixture.root.resolve())
            self.assertFalse(any(p.is_symlink() for p in (fixture.path,*fixture.path.parents)))
        finally:fixture.doCleanups()

    def test_production_still_rejects_symlink_parent(self):
        with tempfile.TemporaryDirectory(prefix='loom-guarded-link-') as folder:
            root=Path(folder).resolve();(root/'real').mkdir();(root/'alias').symlink_to('real',target_is_directory=True)
            p=root/'alias'/c.RECEIPT;p.write_text('{}')
            with self.assertRaises(ValueError):c.checked_receipt(p,c.native.graph.sha(p))
