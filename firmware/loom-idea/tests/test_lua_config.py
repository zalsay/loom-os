"""Strict defaults plus actual pinned headers; not a mock Lua configuration."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
PROJECT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(PROJECT/'tools'))
import verify_lua
import prepare_lua

class LuaConfigTests(unittest.TestCase):
    def parse(self,text):
        with tempfile.TemporaryDirectory(prefix='loom-lua-config-') as folder:
            path=Path(folder)/'defaults'; path.write_text(text)
            return verify_lua.lua_stack_limit(path)

    def test_real_defaults_and_pinned_headers(self):
        value=verify_lua.lua_stack_limit()
        self.assertEqual(value,1000000)
        source='#include "lua.h"\n_Static_assert(LUAI_MAXSTACK==1000000,"stack");\n_Static_assert(sizeof(lua_Integer)==4,"integer");\n_Static_assert(sizeof(lua_Number)==4,"number");\n'
        result=subprocess.run(['/usr/bin/clang','-x','c','-std=c11','-fsyntax-only','-Werror',
            '-DCONFIG_LUA_MAXSTACK='+str(value),'-I'+str(prepare_lua.DESTINATION/'include'),
            '-I'+str(prepare_lua.DESTINATION/'lua'),'-'],input=source,capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_missing(self):
        with self.assertRaises(ValueError): self.parse('# no stack setting\n')

    def test_duplicate(self):
        with self.assertRaises(ValueError): self.parse('CONFIG_LUA_MAXSTACK=1000000\n'*2)

    def test_negative(self):
        with self.assertRaises(ValueError): self.parse('CONFIG_LUA_MAXSTACK=-1\n')

    def test_non_decimal(self):
        for value in ('abc','1e6','"1000000"','1000000 # comment'):
            with self.subTest(value=value),self.assertRaises(ValueError):
                self.parse('CONFIG_LUA_MAXSTACK='+value+'\n')

    def test_other_values(self):
        for value in ('0','999999','1000001','01000000'):
            with self.subTest(value=value),self.assertRaises(ValueError):
                self.parse('CONFIG_LUA_MAXSTACK='+value+'\n')

if __name__=='__main__': unittest.main()
