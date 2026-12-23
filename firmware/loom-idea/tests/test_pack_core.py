import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

PROJECT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('pack_core_test',PROJECT/'tools/pack_core.py')
pack=importlib.util.module_from_spec(spec); spec.loader.exec_module(pack)

class PackCoreTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='loom-core-pack-')
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve()/'source'; self.root.mkdir()
        for _,relative,_ in pack.SOURCES:
            target=self.root/relative; target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes((pack.ROOT/relative).read_bytes())

    def test_actual_sources_exact(self):
        header,report=pack.pack()
        self.assertEqual((header,report),pack.pack(self.root))
        self.assertEqual(len(report['modules']),3)
        self.assertFalse(report['filesystem_provider'])
        self.assertFalse(report['launcher_bootstrap'])

    def test_deterministic(self):
        self.assertEqual(pack.pack(self.root),pack.pack(self.root))

    def test_bom_only_transformation(self):
        _,report=pack.pack(self.root)
        for row in report['modules']:
            raw=(self.root/row['path']).read_bytes()
            body=raw[3:] if raw.startswith(b'\xef\xbb\xbf') else raw
            self.assertEqual(row['payload_sha256'],hashlib.sha256(body).hexdigest())
        navigation=report['modules'][1]
        self.assertEqual(navigation['bom_skipped'],3)
        self.assertIn(b'\r\n',(self.root/navigation['path']).read_bytes())

    def test_changed_bytes_rejected(self):
        path=self.root/'core/errors.lua'; path.write_bytes(path.read_bytes()+b'\n')
        with self.assertRaises(ValueError): pack.pack(self.root)

    def test_missing_source_rejected(self):
        (self.root/'api/nav.lua').unlink()
        with self.assertRaises(ValueError): pack.pack(self.root)

    def test_file_symlink_rejected(self):
        path=self.root/'core/errors.lua'; path.unlink(); path.symlink_to(pack.ROOT/'core/errors.lua')
        with self.assertRaises(ValueError): pack.pack(self.root)

    def test_parent_symlink_rejected(self):
        link=self.root.parent/'linked'; link.symlink_to(self.root,target_is_directory=True)
        with self.assertRaises(ValueError): pack.pack(link)

    def test_generated_content_and_identical_repeat(self):
        directory=self.root.parent/'generated'
        a=pack.generate(directory,self.root)
        self.assertEqual(a,pack.generate(directory,self.root))
        self.assertEqual(a,json.loads((directory/'loom_core_assets.json').read_text()))
        self.assertEqual(a['header_sha256'],hashlib.sha256((directory/'loom_core_assets.h').read_bytes()).hexdigest())

    def test_existing_output_mismatch_rejected(self):
        directory=self.root.parent/'generated'; pack.generate(directory,self.root)
        (directory/'loom_core_assets.h').write_bytes(b'changed')
        with self.assertRaises(FileExistsError): pack.generate(directory,self.root)

    def test_output_symlink_and_bad_input_no_output(self):
        directory=self.root.parent/'generated'
        directory.symlink_to(self.root,target_is_directory=True)
        with self.assertRaises(ValueError): pack.generate(directory,self.root)
        (self.root/'core/errors.lua').write_bytes(b'changed')
        output=self.root.parent/'absent'
        with self.assertRaises(ValueError): pack.generate(output,self.root)
        self.assertFalse(output.exists())

if __name__=='__main__': unittest.main()
