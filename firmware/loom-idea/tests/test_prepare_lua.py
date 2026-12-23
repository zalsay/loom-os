import importlib.util
from pathlib import Path
import shutil
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('prepare_lua_tested', PROJECT/'tools/prepare_lua.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class LuaDependencyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='loom-lua-pin-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.source = self.root/'source'
        shutil.copytree(module.DESTINATION, self.source)

    def test_real_pin_and_32_official_library_sources(self):
        report=module.verify(self.source)
        self.assertEqual(report['version'],'5.5.0~7')
        self.assertEqual(len(report['files']),117)
        self.assertEqual(len(report['library_sources']),32)
        self.assertNotIn('lua/lua.c',report['library_sources'])
        self.assertIn('#define LUA_32BITS\t1',(self.source/'include/luaconf.h').read_text())

    def test_copy_readback(self):
        out=self.root/'copied'
        result=module.prepare(self.source,out)
        self.assertEqual(module.verify(out)['tree_sha256'], result['tree_sha256'])

    def test_refuse_existing_destination(self):
        with self.assertRaises(FileExistsError): module.prepare(self.source,self.source)

    def test_refuse_tampered_source(self):
        p=self.source/'lua/lapi.c'
        p.write_bytes(p.read_bytes()+b'\n')
        with self.assertRaises(ValueError): module.verify(self.source)

    def test_refuse_tampered_checksum(self):
        p=self.source/'CHECKSUMS.json'
        p.write_bytes(p.read_bytes()+b' ')
        with self.assertRaises(ValueError): module.verify(self.source)

    def test_refuse_extra_file(self):
        (self.source/'unlisted.c').write_bytes(b'')
        with self.assertRaises(ValueError): module.verify(self.source)

    def test_refuse_missing_file(self):
        (self.source/'lua/lapi.c').unlink()
        with self.assertRaises(ValueError): module.verify(self.source)

    def test_refuse_symlink_file(self):
        p=self.source/'lua/lapi.c'
        p.unlink(); p.symlink_to(module.DESTINATION/'lua/lapi.c')
        with self.assertRaises(ValueError): module.verify(self.source)

    def test_refuse_symlink_destination(self):
        link=self.root/'linked'; link.symlink_to(self.source,target_is_directory=True)
        with self.assertRaises(FileExistsError): module.prepare(self.source,link)

if __name__=='__main__': unittest.main()
