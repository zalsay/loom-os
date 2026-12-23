import hashlib
from pathlib import Path
import subprocess
import tempfile
import unittest

from tools import mosaico_build_guard as guard

ROOT = guard.ROOT
CMAKE = ROOT/'firmware/.build-cache/idf-tools/tools/cmake/4.0.3/CMake.app/Contents/bin/cmake'
NINJA = ROOT/'firmware/.build-cache/idf-tools/tools/ninja/1.12.1/ninja'


class GraphTests(unittest.TestCase):
    def test_transitive_blocker(self):
        graph = guard.ninja_graph('build app: phony lib\nbuild lib: phony || loom_legacy_no_device\n')
        self.assertEqual(guard.dependency_path(graph, 'app'), ['app', 'lib', 'loom_legacy_no_device'])

    def test_no_blocker(self):
        self.assertIsNone(guard.dependency_path(guard.ninja_graph('build app: phony lib\n'), 'app'))

    def test_cycles_terminate(self):
        self.assertIsNone(guard.dependency_path({'a':['b'], 'b':['a']}, 'a'))

    def test_missing_target_rejected(self):
        with self.assertRaises(ValueError): guard.dependency_path({}, 'app')

    def test_ninja_escaping(self):
        self.assertEqual(guard.ninja_words('a$ b c$:d e$$f'), ['a b', 'c:d', 'e$f'])

    def test_unknown_variable_rejected(self):
        with self.assertRaises(ValueError): guard.ninja_words('$unknown/file')

    def test_continuation_and_alias(self):
        graph = guard.ninja_graph('build app | ${cmake_ninja_workdir}app: phony $\n lib\n')
        self.assertEqual(graph, {'app':['lib']})

    def test_conflicting_edge_rejected(self):
        with self.assertRaises(ValueError): guard.ninja_graph('build a: phony b\nbuild a: phony c\n')

    def test_malformed_edge_rejected(self):
        with self.assertRaises(ValueError): guard.ninja_graph('build app phony x\n')

    def test_exact_transform_preserves_old_profile(self):
        original = guard.PROFILE.read_text()
        digest = hashlib.sha256(original.encode()).hexdigest()
        value = guard.guarded_profile(original, digest, guard.HELPER.read_text())
        self.assertEqual(guard.PROFILE.read_text(), original)
        self.assertIn('add_dependencies(${target} loom_legacy_no_device)', value)
        self.assertIn('flash targets blocked', value)
        self.assertNotIn(guard.OLD_CONDITION, value)

    def test_wrong_digest_rejected(self):
        with self.assertRaises(ValueError): guard.guarded_profile(guard.PROFILE.read_text(), '0'*64, guard.HELPER.read_text())

    def test_wrong_helper_rejected(self):
        original = guard.PROFILE.read_text()
        with self.assertRaises(ValueError): guard.guarded_profile(original, hashlib.sha256(original.encode()).hexdigest(), 'fake')


class OfficialCmakeTests(unittest.TestCase):
    def configure(self, tmp, kind='STATIC', wrong_origin=False, imported=False, old=False):
        root = Path(tmp)
        origin = root/('wrong' if wrong_origin else 'idf/components/efuse')
        origin.mkdir(parents=True)
        (origin/'dummy.c').write_text('int fixture_efuse(void) { return 1; }\n')
        declaration = ('add_library(__idf_efuse STATIC IMPORTED GLOBAL)' if imported else
            ('add_executable(__idf_efuse dummy.c)' if kind == 'EXECUTABLE' else
             'add_library(__idf_efuse STATIC dummy.c)'))
        (origin/'CMakeLists.txt').write_text(declaration+'\n')
        helper = guard.HELPER.read_text() if not old else '''function(loom_legacy_target_should_block target result)
if(target MATCHES "(^flash$|(^|-)flash$|^erase[-_]|^monitor$|^merge-bin$|efuse)")
set(${result} TRUE PARENT_SCOPE)
else()
set(${result} FALSE PARENT_SCOPE)
endif()
endfunction()
'''
        actions = ('flash','app-flash','erase-flash','monitor','merge-bin','efuse-burn',
                   'espefuse','efuse_common_table','show-efuse-table')
        text = 'cmake_minimum_required(VERSION 3.22)\nproject(guard_fixture C)\n'
        text += f'set(IDF_PATH "{root}/idf")\nadd_subdirectory("{origin}" efuse)\n'
        text += helper
        text += 'add_custom_target(loom_legacy_no_device COMMAND "${CMAKE_COMMAND}" -E false)\n'
        text += 'add_custom_target(app DEPENDS __idf_efuse)\n'
        for name in actions:
            text += f'add_custom_target({name} COMMAND "${{CMAKE_COMMAND}}" -E touch "{root}/DEVICE_EXECUTED")\n'
        for name in ('__idf_efuse', *actions):
            text += f'loom_legacy_target_should_block({name} stop)\nif(stop)\nadd_dependencies({name} loom_legacy_no_device)\nendif()\n'
        (root/'CMakeLists.txt').write_text(text)
        result = subprocess.run([str(CMAKE), '-S', str(root), '-B', str(root/'build'), '-G','Ninja',
            '-DCMAKE_MAKE_PROGRAM='+str(NINJA)], capture_output=True, text=True, timeout=30)
        return result, root, actions

    def test_sdk_library_builds_and_all_host_actions_stay_blocked(self):
        with tempfile.TemporaryDirectory(prefix='loom-guard-fixture-') as tmp:
            result, root, actions = self.configure(tmp)
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
            graph = guard.ninja_graph((root/'build/build.ninja').read_text())
            self.assertIsNone(guard.dependency_path(graph, 'app'))
            for action in actions:
                self.assertIsNotNone(guard.dependency_path(graph, action), action)
            build = subprocess.run([str(CMAKE),'--build',str(root/'build'),'--target','app','--','-j2'], capture_output=True, text=True, timeout=20)
            self.assertEqual(build.returncode, 0, build.stdout+build.stderr)
            for action in actions:
                rejected = subprocess.run([str(NINJA),'-C',str(root/'build'),'-j1',action],capture_output=True,text=True,timeout=10)
                self.assertNotEqual(rejected.returncode,0, action)
                self.assertFalse((root/'DEVICE_EXECUTED').exists(), action)

    def test_old_rule_reproduces_ordinary_build_blocker(self):
        with tempfile.TemporaryDirectory(prefix='loom-guard-old-') as tmp:
            result, root, _ = self.configure(tmp, old=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            graph = guard.ninja_graph((root/'build/build.ninja').read_text())
            self.assertIsNotNone(guard.dependency_path(graph,'app'))
            failed = subprocess.run([str(NINJA),'-C',str(root/'build'),'-j1','app'],capture_output=True,text=True,timeout=20)
            self.assertNotEqual(failed.returncode,0)

    def test_wrong_library_origin_rejected(self):
        with tempfile.TemporaryDirectory(prefix='loom-guard-origin-') as tmp:
            result, _, _ = self.configure(tmp, wrong_origin=True)
            self.assertNotEqual(result.returncode,0)
            self.assertIn('Unproven SDK eFuse library', result.stdout+result.stderr)

    def test_executable_impostor_rejected(self):
        with tempfile.TemporaryDirectory(prefix='loom-guard-exe-') as tmp:
            result, _, _ = self.configure(tmp, kind='EXECUTABLE')
            self.assertNotEqual(result.returncode,0)
            self.assertIn('Unproven SDK eFuse library', result.stdout+result.stderr)

    def test_imported_impostor_rejected(self):
        with tempfile.TemporaryDirectory(prefix='loom-guard-import-') as tmp:
            result, _, _ = self.configure(tmp, imported=True)
            self.assertNotEqual(result.returncode,0)
            self.assertIn('Unproven SDK eFuse library', result.stdout+result.stderr)


if __name__ == '__main__':
    unittest.main()
