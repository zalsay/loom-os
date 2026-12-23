"""Offline-only legacy staging, preservation and build gate contracts."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from tools import mosaico_legacy_build as build
from tools.tests.test_mosaico_legacy_layout import metadata

CMAKE = build.ROOT / "firmware/.build-cache/idf-tools/tools/cmake/4.0.3/CMake.app/Contents/bin/cmake"


class LegacyBuildTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="legacy-build-contract-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()

    def native(self, name):
        return (build.NATIVE / "source" / name).read_text()

    def test_patch_contracts_match_reviewed_native_source(self):
        for name in build.PATCH_NAMES:
            if name != "main/app_recovery.c":
                self.assertNotEqual(build.transform(name, self.native(name)), self.native(name))

    def test_patch_rejects_drift_and_double_application(self):
        for name in build.PATCH_NAMES:
            if name == "main/app_recovery.c":
                continue
            with self.subTest(name=name), self.assertRaises(ValueError):
                build.transform(name, "unrelated source")
            with self.subTest(name=name), self.assertRaises(ValueError):
                build.transform(name, build.transform(name, self.native(name)))

    def test_only_three_sdkconfig_values_change_and_usb_stays_enabled(self):
        before = self.native("sdkconfig")
        after = build.rewrite_config(before)
        changes = [(a, b) for a, b in zip(before.splitlines(), after.splitlines()) if a != b]
        self.assertEqual(len(changes), 3)
        for setting in ("CONFIG_USB_HS_CONSOLE_USB_CDC_AUTO_DOWNLOAD=y", "CONFIG_USB_HS_CONSOLE_USB_CDC_AUTO_INIT=y"):
            self.assertIn(setting, after)
        with self.assertRaises(ValueError):
            build.rewrite_config("CONFIG_PARTITION_TABLE_OFFSET=0x8000\n")

    def test_nand_mount_never_autoformats(self):
        text = build.transform("boards/esp_mosaico/setup_nand_flash.c", self.native("boards/esp_mosaico/setup_nand_flash.c"))
        self.assertIn(".format_if_mount_failed = false", text)
        self.assertNotIn(".format_if_mount_failed = true", text)

    def test_recovery_and_reset_return_before_old_side_effects(self):
        text = build.transform("main/app_fs.c", self.native("main/app_fs.c"))
        recovery = text.split("static esp_err_t run_recovery(void)", 1)[1].split("static void recovery_task", 1)[0]
        self.assertLess(recovery.index("return ESP_OK;"), recovery.index("recover_files("))
        reset = text.split("esp_err_t app_fs_factory_reset(void)", 1)[1]
        self.assertLess(reset.index("return ESP_ERR_NOT_SUPPORTED;"), reset.index("app_fs_wait_recovery("))

    def test_vibe_returns_before_any_old_mode_intent(self):
        text = build.transform("components/app_claw/app_claw_cli.c", self.native("components/app_claw/app_claw_cli.c"))
        body = text.split("static esp_err_t request_vibe_mode(void)", 1)[1]
        self.assertLess(body.index("return ESP_ERR_NOT_SUPPORTED;"), body.index("esp_partition_find_first("))

    def test_build_command_has_fixed_target_and_os_network_denial(self):
        argv = build.build_argv()
        self.assertEqual(argv[:3], ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)"])
        self.assertTrue(argv[-1].endswith("exec ninja -C build -j4 loom_legacy_images"))
        self.assertNotIn("OFFLINE", " ".join(build.build_environment().keys()))

    def test_export_detects_existing_python_before_system_python(self):
        env = build.build_environment()
        self.assertEqual(env['PATH'].split(':')[0], str(Path(env['IDF_PYTHON_ENV_PATH']) / 'bin'))
        self.assertTrue((Path(env['IDF_PYTHON_ENV_PATH']) / 'bin/python3').is_file())

    def fixture(self):
        cache = self.root / "builds"
        cache.mkdir()
        native = self.root / "native"
        source = native / "source"
        names = (*build.PATCH_NAMES, "sdkconfig", "tools/cmake/retained_recovery.cmake",
                 "components/gen_bmgr_codes/CMakeLists.txt", "components/gen_bmgr_codes/idf_component.yml", "dependencies.lock")
        for name in names:
            path = source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if name in ("components/gen_bmgr_codes/CMakeLists.txt", "components/gen_bmgr_codes/idf_component.yml", "dependencies.lock"):
                path.write_text(str(source))
            else:
                shutil.copyfile(build.NATIVE / "source" / name, path)
        (source / "build").mkdir()
        (source / "build/old-result").write_text("must not copy")
        private = self.root / "private"
        private.mkdir(mode=0o700)
        table = private / "table.bin"
        table.write_bytes(metadata())
        table.chmod(0o600)
        pins = {"firmware/esp-mosaico-claw/" + name: build.digest(source / name) for name in build.PATCH_NAMES}
        return cache, native, table, pins

    def test_fresh_copy_isolated_original_unchanged_and_report_exclusive(self):
        cache, native, table, pins = self.fixture()
        destination = cache / "2026-10-30-legacy-build-221/source"
        with mock.patch.object(build, "BUILDS", cache), mock.patch.object(build, "NATIVE", native):
            result = build.prepare(destination, table, pins)
            self.assertTrue(result["original_source_unchanged"])
            self.assertFalse(result["deployment_ready"])
            self.assertFalse((destination / "build").exists())
            self.assertNotEqual((destination / "main/app_fs.c").stat().st_ino, (native / "source/main/app_fs.c").stat().st_ino)
            self.assertEqual((destination / "dependencies.lock").read_text(), str(destination))
            self.assertEqual((destination / "components/gen_bmgr_codes/idf_component.yml").read_text(), str(destination))
            with self.assertRaises(ValueError):
                build.prepare(destination, table, pins)
        self.assertEqual(json.loads((destination.parent / "LEGACY.SOURCE.json").read_text()), result)

    def test_reject_destination_outside_cache_and_existing_parent(self):
        cache, native, table, pins = self.fixture()
        with mock.patch.object(build, "BUILDS", cache), mock.patch.object(build, "NATIVE", native):
            for target in (self.root / "source", cache / "native/source", cache / "2026-10-30-legacy-build-221/other"):
                with self.assertRaises(ValueError):
                    build.prepare(target, table, pins)
            parent = cache / "2026-10-30-legacy-build-221"
            parent.mkdir()
            with self.assertRaises(ValueError):
                build.prepare(parent / "source", table, pins)

    def test_reject_symlink_patch_parent_before_copy(self):
        cache, native, table, pins = self.fixture()
        main = native / "source/main"
        main.rename(native / "old-main")
        main.symlink_to(native / "old-main", target_is_directory=True)
        target = cache / "2026-10-30-legacy-build-221/source"
        with mock.patch.object(build, "BUILDS", cache), mock.patch.object(build, "NATIVE", native):
            with self.assertRaisesRegex(ValueError, "symlink"):
                build.prepare(target, table, pins)
        self.assertFalse(target.parent.exists())

    def test_source_hash_drift_is_rejected_before_copy(self):
        cache, native, table, pins = self.fixture()
        (native / "source/main/app_fs.c").write_text("changed")
        target = cache / "2026-10-30-legacy-build-221/source"
        with mock.patch.object(build, "BUILDS", cache), mock.patch.object(build, "NATIVE", native):
            with self.assertRaisesRegex(ValueError, "snapshot"):
                build.prepare(target, table, pins)
        self.assertFalse(target.parent.exists())

    def test_reject_overlay_output_symlink_before_copy(self):
        cache, native, table, pins = self.fixture()
        (native / "source/partitions.legacy.csv").symlink_to(table)
        target = cache / "2026-10-30-legacy-build-221/source"
        with mock.patch.object(build, "BUILDS", cache), mock.patch.object(build, "NATIVE", native):
            with self.assertRaisesRegex(ValueError, "overlay target"):
                build.prepare(target, table, pins)
        self.assertFalse(target.parent.exists())

    def test_reject_overlay_output_regular_file_before_copy(self):
        cache, native, table, pins = self.fixture()
        (native / "source/tools/cmake/legacy_layout.cmake").write_text("do not overwrite")
        target = cache / "2026-10-30-legacy-build-221/source"
        with mock.patch.object(build, "BUILDS", cache), mock.patch.object(build, "NATIVE", native):
            with self.assertRaisesRegex(ValueError, "overlay target"):
                build.prepare(target, table, pins)
        self.assertFalse(target.parent.exists())

    def test_factory_receipt_compiles_and_rejects_all_wrong_identities(self):
        (self.root / "app_recovery.h").write_text("typedef int esp_err_t;\n#define ESP_OK 0\n#define ESP_ERR_INVALID_STATE 1\n")
        (self.root / "esp_log.h").write_text("#define ESP_LOGI(...) ((void)0)\n")
        (self.root / "esp_ota_ops.h").write_text("""
#include <stddef.h>
#define ESP_PARTITION_TYPE_APP 0
#define ESP_PARTITION_SUBTYPE_APP_FACTORY 0
typedef struct {int type,subtype,address,size; char label[17];} esp_partition_t;
const esp_partition_t *esp_ota_get_running_partition(void);
""")
        (self.root / "test.c").write_text("""
#include <assert.h>
#include <string.h>
#include "esp_ota_ops.h"
static esp_partition_t value; static int null_value;
const esp_partition_t *esp_ota_get_running_partition(void) {return null_value?NULL:&value;}
extern int app_recovery_mark_healthy(void);
int main(void) {
 value=(esp_partition_t){0,0,0x20000,0x7d0000,"factory"};
 assert(app_recovery_mark_healthy()==0);
 null_value=1; assert(app_recovery_mark_healthy()!=0); null_value=0;
 int *fields[]={&value.type,&value.subtype,&value.address,&value.size};
 for(int i=0;i<4;i++){int old=*fields[i];*fields[i]=old+1;assert(app_recovery_mark_healthy()!=0);*fields[i]=old;}
 strcpy(value.label,"main_app"); assert(app_recovery_mark_healthy()!=0);
 return 0;
}
""")
        subprocess.run(["/usr/bin/cc", "-std=c11", "-Wall", "-Werror", "-I", str(self.root),
                        str(build.OVERLAY / "app_recovery.c"), str(self.root / "test.c"), "-o", str(self.root / "test")], check=True, timeout=20)
        subprocess.run([str(self.root / "test")], check=True, timeout=5)

    def cmake_fixture(self, offset="0x9000", wrong_size=False):
        # Mock commands only. No esptool or device program is present.
        text = '''cmake_minimum_required(VERSION 3.19)
project(gate NONE)
set(CONFIG_PARTITION_TABLE_OFFSET @OFFSET@)
set(CONFIG_PARTITION_TABLE_CUSTOM_FILENAME partitions.legacy.csv)
function(partition_table_get_partition_info out query field)
 string(REGEX REPLACE ".* " "" name "${query}")
 if(name STREQUAL factory)
  set(v_offset 0x20000)
  set(v_size FACTORY_SIZE)
 elseif(name STREQUAL ui_apps)
  set(v_offset 0x7f0000)
  set(v_size 0x320000)
 else()
  set(v_offset 0xb10000)
  set(v_size 0x2ee000)
 endif()
 set(${out} "${v_${field}}" PARENT_SCOPE)
endfunction()
function(idf_build_get_property out property)
 set(${out} "${CMAKE_BINARY_DIR}" PARENT_SCOPE)
endfunction()
function(partition_table_add_check_size_target name)
 add_custom_target(${name})
endfunction()
foreach(t app partition_table_bin assets_ui_apps_bin littlefs_system_bin)
 add_custom_target(${t})
endforeach()
add_custom_target(flash COMMAND ${CMAKE_COMMAND} -E touch ${CMAKE_BINARY_DIR}/DEVICE_ACCESSED)
set_property(TARGET flash PROPERTY FLASH_FILE "forbidden")
add_subdirectory(child)
include(OVERLAY)
'''
        text = text.replace("@OFFSET@", offset).replace("FACTORY_SIZE", "0x1000" if wrong_size else "0x7d0000").replace("OVERLAY", str(build.OVERLAY / "legacy_layout.cmake"))
        (self.root / "CMakeLists.txt").write_text(text)
        (self.root / "child").mkdir()
        (self.root / "child/CMakeLists.txt").write_text("add_custom_target(system-flash COMMAND ${CMAKE_COMMAND} -E touch ${CMAKE_BINARY_DIR}/DEVICE_ACCESSED)\n")
        return subprocess.run([str(CMAKE), "-S", str(self.root), "-B", str(self.root / "out")], capture_output=True, text=True, timeout=20)

    def test_cmake_build_only_and_root_child_device_targets_blocked(self):
        result = self.cmake_fixture(offset="36864")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        result = subprocess.run([str(CMAKE), "--build", str(self.root / "out"), "--target", "loom_legacy_images"], capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for target in ("flash", "system-flash"):
            result = subprocess.run([str(CMAKE), "--build", str(self.root / "out"), "--target", target], capture_output=True, text=True, timeout=20)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("BLOCKED", result.stdout)
            self.assertFalse((self.root / "out/DEVICE_ACCESSED").exists())

    def test_cmake_rejects_wrong_table_offset(self):
        self.assertNotEqual(self.cmake_fixture(offset="0x8000").returncode, 0)

    def test_cmake_rejects_wrong_partition_size(self):
        self.assertNotEqual(self.cmake_fixture(wrong_size=True).returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
