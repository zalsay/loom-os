"""Configure the project-local CMake hook; not image-verifier or device tests."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT.parents[1]
HOOK = PROJECT / 'bootloader_components/loom_boot_size/CMakeLists.txt'
CMAKE = shutil.which('cmake') or str(ROOT / (
    'firmware/.build-cache/idf-tools/tools/cmake/4.0.3/'
    'CMake.app/Contents/bin/cmake'))


class BootSizeConfiguration(unittest.TestCase):
    def configure(self, kind='STATIC', *, boot=True, early=False):
        with tempfile.TemporaryDirectory(prefix='loom-boot-size-') as folder:
            source = Path(folder)
            (source / 'dummy.c').write_text('int loom_size_fixture(void) { return 0; }\n')
            if kind == 'MISSING':
                library = ''
            elif kind == 'IMPORTED':
                library = 'add_library(verify STATIC IMPORTED)'
            elif kind == 'INTERFACE':
                library = 'add_library(verify INTERFACE)'
            else:
                library = f'add_library(verify {kind} dummy.c)\ntarget_compile_options(verify PRIVATE -Os)'
            (source / 'CMakeLists.txt').write_text('''cmake_minimum_required(VERSION 3.22)
project(loom_boot_size_fixture C)
function(idf_component_register)
    cmake_parse_arguments(ARG "" "" "REQUIRES" ${ARGN})
    set_property(GLOBAL PROPERTY registered_requires "${ARG_REQUIRES}")
endfunction()
function(idf_component_get_property output component property)
    if(NOT component STREQUAL "esp_image_verify" OR NOT property STREQUAL "COMPONENT_LIB")
        message(FATAL_ERROR "Unexpected component lookup")
    endif()
    set(${output} verify PARENT_SCOPE)
endfunction()
add_library(app STATIC dummy.c)
target_compile_options(app PRIVATE -Os)
''' + library + f'''
set(BOOTLOADER_BUILD {'ON' if boot else 'OFF'})
set(CMAKE_BUILD_EARLY_EXPANSION {'ON' if early else 'OFF'})
include("{HOOK.as_posix()}")
if(TARGET verify)
    get_target_property(options verify COMPILE_OPTIONS)
    get_target_property(interface_options verify INTERFACE_COMPILE_OPTIONS)
endif()
get_target_property(app_options app COMPILE_OPTIONS)
get_property(requires GLOBAL PROPERTY registered_requires)
file(WRITE "${{CMAKE_BINARY_DIR}}/options.txt"
    "verify=${{options}}\\napp=${{app_options}}\\nrequires=${{requires}}\\ninterface=${{interface_options}}\\n")
''')
            result = subprocess.run([CMAKE, '-S', str(source), '-B', str(source/'build'),
                '-DCMAKE_C_COMPILER=/usr/bin/clang'], capture_output=True, text=True, timeout=15)
            data = source/'build/options.txt'
            options = dict(line.split('=', 1) for line in data.read_text().splitlines()) if data.exists() else {}
            return result.returncode, result.stdout + result.stderr, options

    def test_only_bootloader_verify_gets_private_oz(self):
        code, log, options = self.configure()
        self.assertEqual(code, 0, log)
        self.assertEqual(options['verify'], '-Os;-Oz')
        self.assertEqual(options['app'], '-Os')
        self.assertNotIn('-Oz', options['interface'])
        self.assertEqual(options['requires'], 'esp_image_verify')

    def test_app_build_is_rejected(self):
        code, log, _ = self.configure(boot=False)
        self.assertNotEqual(code, 0)
        self.assertIn('loom_boot_size is bootloader-only', log)

    def test_missing_library_is_rejected(self):
        code, log, _ = self.configure('MISSING')
        self.assertNotEqual(code, 0)
        self.assertIn('esp_image_verify target is missing', log)

    def test_interface_library_is_rejected(self):
        code, log, _ = self.configure('INTERFACE')
        self.assertNotEqual(code, 0)
        self.assertIn('requires a local STATIC_LIBRARY', log)

    def test_object_library_is_rejected(self):
        code, log, _ = self.configure('OBJECT')
        self.assertNotEqual(code, 0)
        self.assertIn('requires a local STATIC_LIBRARY', log)

    def test_imported_library_is_rejected(self):
        code, log, _ = self.configure('IMPORTED')
        self.assertNotEqual(code, 0)
        self.assertIn('requires a local STATIC_LIBRARY', log)

    def test_early_expansion_does_not_modify_libraries(self):
        code, log, options = self.configure(boot=False, early=True)
        self.assertEqual(code, 0, log)
        self.assertEqual(options['verify'], '-Os')
        self.assertEqual(options['app'], '-Os')
        self.assertEqual(options['requires'], 'esp_image_verify')

    def test_early_expansion_does_not_require_library_target(self):
        code, log, options = self.configure('MISSING', boot=False, early=True)
        self.assertEqual(code, 0, log)
        self.assertEqual(options['app'], '-Os')
        self.assertEqual(options['requires'], 'esp_image_verify')


if __name__ == '__main__':
    unittest.main()
