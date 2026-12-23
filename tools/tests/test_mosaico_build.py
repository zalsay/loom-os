import importlib.util
import hashlib
import json
import os
import signal
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


DRIVER_PATH = Path(__file__).resolve().parents[1] / "mosaico_build.py"
SPEC = importlib.util.spec_from_file_location("mosaico_build", DRIVER_PATH)
mosaico_build = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mosaico_build)


def git(*args, cwd):
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


class MosaicoBuildTests(unittest.TestCase):
    def make_component_repair_fixture(self):
        tmp = tempfile.TemporaryDirectory(prefix="mosaico-component-repair-test-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        cache_root = root / ".build-cache"
        source = cache_root / "builds" / "fixture-build" / "source"
        managed_root = source / "managed_components"
        managed_component = managed_root / mosaico_build.REPAIR_COMPONENT_DIR
        managed_component.mkdir(parents=True)
        (source / "dependencies.lock").write_text("fixture lock\n", encoding="utf-8")
        (managed_component / "idf_component.yml").write_text(
            "version: 1.2.1\n", encoding="utf-8"
        )
        (managed_component / "component.c").write_bytes(b"component data\n")

        component_cache = cache_root / "idf-component-cache"
        cached_component = (
            component_cache / "service_fixture" /
            f"{mosaico_build.REPAIR_COMPONENT_DIR}_{mosaico_build.REPAIR_COMPONENT_VERSION}_"
            f"{mosaico_build.REPAIR_COMPONENT_HASH[:8]}"
        )
        cached_component.mkdir(parents=True)
        (cached_component / "idf_component.yml").write_text(
            "version: 1.2.1\n", encoding="utf-8"
        )
        (cached_component / "component.c").write_bytes(b"component data\n")

        tools_root = cache_root / "idf-tools"
        python = tools_root / "python_env" / "fixture" / "bin" / "python"
        python.parent.mkdir(parents=True)
        python.write_bytes(b"fixture interpreter")
        sibling = managed_root / "espressif__esp_lcd_touch_cst9220"
        sibling.mkdir()
        (sibling / "keep.txt").write_text("leave me\n", encoding="utf-8")

        context = Mock()
        context.build_id = "fixture-build"
        context.session_id = "fixture-session"
        context.manifest = {
            "stages": {"tools": {"status": "succeeded"}, "configure": {"status": "succeeded"}},
            "paths": {
                "idf_component_cache": str(component_cache),
                "idf_tools": str(tools_root),
            },
        }
        return cache_root, source, managed_component, cached_component, sibling, context

    def make_mcpwm_patch_fixture(self):
        tmp = tempfile.TemporaryDirectory(prefix="mosaico-mcpwm-patch-test-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        idf = root / "esp-idf"
        idf.mkdir()
        git("init", "-q", cwd=idf)
        git("config", "user.email", "test@example.invalid", cwd=idf)
        git("config", "user.name", "MCPWM Patch Test", cwd=idf)

        header = "components/esp_driver_mcpwm/include/driver/mcpwm_timer.h"
        source = "components/esp_driver_mcpwm/src/mcpwm_timer.c"
        before = {
            header: b"fixture timer header\n",
            source: b"fixture timer source\n",
        }
        after = {
            header: b"fixture timer header\nfixture accessor declaration\n",
            source: b"fixture timer source\nfixture accessor implementation\n",
        }
        for relative, content in before.items():
            path = idf / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)

        patch_lines = []
        additions = {
            header: "fixture accessor declaration",
            source: "fixture accessor implementation",
        }
        for relative, content in before.items():
            original_line = content.decode("utf-8").rstrip("\n")
            patch_lines.extend([
                f"diff --git a/{relative} b/{relative}",
                f"--- a/{relative}",
                f"+++ b/{relative}",
                "@@ -1 +1,2 @@",
                f" {original_line}",
                f"+{additions[relative]}",
            ])
        patch_path = root / "mcpwm.patch"
        patch_path.write_text("\n".join(patch_lines) + "\n", encoding="utf-8")
        git("add", "-A", cwd=idf)
        git("commit", "-qm", "pinned fixture sdk", cwd=idf)
        sdk_commit = git("rev-parse", "HEAD", cwd=idf)

        patch_hashes = {
            relative: {
                "preimage_sha256": hashlib.sha256(before[relative]).hexdigest(),
                "postimage_sha256": hashlib.sha256(after[relative]).hexdigest(),
            }
            for relative in before
        }
        upstream_commit = "a" * 40
        metadata_path = root / "mcpwm_patch.json"
        metadata = {
            "format_version": 1,
            "patch_file": patch_path.as_posix(),
            "patch_sha256": mosaico_build.sha256_file(patch_path),
            "target": {
                "repository": mosaico_build.IDF_URL,
                "required_commit": sdk_commit,
                "files": [
                    {"path": relative, **patch_hashes[relative]}
                    for relative in before
                ],
            },
            "upstream_reference": {"commit": upstream_commit},
        }
        metadata_path.write_text(json.dumps(metadata), encoding="utf-8")

        context = Mock()
        context.root = root
        context.session_id = "fixture-session"
        context.manifest = {"stages": {}}
        context.remaining.return_value = 30
        context.save = Mock()

        def run_command(argv, *, cwd, env=None):
            subprocess.run(argv, cwd=cwd, env=env, check=True, capture_output=True, text=True)

        context.run.side_effect = run_command
        fixture = {
            "root": root,
            "idf": idf,
            "header": idf / header,
            "source": idf / source,
            "patch_path": patch_path,
            "metadata_path": metadata_path,
            "before": before,
            "after": after,
            "patch_hashes": patch_hashes,
            "sdk_commit": sdk_commit,
            "upstream_commit": upstream_commit,
            "context": context,
        }
        fixture["overrides"] = patch.multiple(
            mosaico_build,
            REPO_ROOT=root,
            MCPWM_PATCH_METADATA=metadata_path,
            MCPWM_PATCH_FILE=patch_path,
            MCPWM_PATCH_SHA256=metadata["patch_sha256"],
            MCPWM_PATCH_UPSTREAM_COMMIT=upstream_commit,
            MCPWM_PATCH_FILES=patch_hashes,
            IDF_COMMIT=sdk_commit,
        )
        return fixture

    def make_package_fixture(self, root):
        source = root / "source"
        build_dir = source / "build"
        files = {
            "bootloader/bootloader.bin": b"bootloader image\n",
            "mosaico.bin": b"application image\n",
            "partition_table/partition-table.bin": b"partition table\n",
            "config/sdkconfig.json": b'{"SPIRAM": true}\n',
            "recovery/bundle/recovery.bin": b"recovery image\n",
        }
        for relative, content in files.items():
            path = build_dir / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        recovery_manifest = {
            "schema_version": 1,
            "version": "0.5.0",
            "compatibility": {"target": "esp32s31"},
            "images": {
                "recovery": {
                    "file": "recovery.bin",
                    "sha256": hashlib.sha256(files["recovery/bundle/recovery.bin"]).hexdigest(),
                    "size": len(files["recovery/bundle/recovery.bin"]),
                },
            },
        }
        recovery_manifest_path = build_dir / "recovery/bundle/manifest.json"
        recovery_manifest_path.write_text(json.dumps(recovery_manifest), encoding="utf-8")
        flash_files = {
            "0x0": "bootloader/bootloader.bin",
            "0x10000": "mosaico.bin",
        }
        flasher_data = {
            "flash_files": flash_files,
            "partition-table": {"file": "partition_table/partition-table.bin"},
        }
        (build_dir / "flasher_args.json").write_text(json.dumps(flasher_data), encoding="utf-8")
        (build_dir / "flash_args").write_text("--flash_mode dio\n", encoding="utf-8")
        (source / "tools").mkdir(parents=True)
        (source / "tools/package_firmware.py").write_text("# fixture package script\n", encoding="utf-8")
        return source, build_dir, recovery_manifest_path, files

    def mcpwm_patch_overrides(self, fixture):
        return fixture["overrides"]

    def test_build_id_rejects_path_traversal(self):
        for value in ("../outside", "/tmp/build", "", "has space"):
            with self.subTest(value=value), self.assertRaises(mosaico_build.BuildError):
                mosaico_build.validate_build_id(value)
        self.assertEqual(mosaico_build.validate_build_id("charge-2026.10_17"), "charge-2026.10_17")

    def test_touch_sensor_pin_provenance_is_pinned_to_known_good_lock(self):
        source_metadata = mosaico_build.REPO_ROOT / mosaico_build.TOUCH_SENSOR_FSM_PIN_METADATA
        with tempfile.TemporaryDirectory(prefix="mosaico-touch-pin-test-") as tmp_text:
            root = Path(tmp_text)
            metadata_path = root / mosaico_build.TOUCH_SENSOR_FSM_PIN_METADATA
            metadata_path.parent.mkdir(parents=True)
            metadata_path.write_bytes(source_metadata.read_bytes())
            with patch.object(mosaico_build, "REPO_ROOT", root):
                metadata, digest = mosaico_build._load_touch_sensor_fsm_pin_metadata()
                self.assertEqual(digest, mosaico_build.TOUCH_SENSOR_FSM_PIN_METADATA_SHA256)
                self.assertEqual(
                    metadata["lock_evidence"]["sha256"],
                    mosaico_build.TOUCH_SENSOR_FSM_BASELINE_LOCK_SHA256,
                )

                metadata["lock_evidence"]["sha256"] = "0" * 64
                metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
                tampered_digest = mosaico_build.sha256_file(metadata_path)
                with patch.object(
                    mosaico_build, "TOUCH_SENSOR_FSM_PIN_METADATA_SHA256", tampered_digest,
                ), self.assertRaisesRegex(mosaico_build.BuildError, "known-good dependency lock"):
                    mosaico_build._load_touch_sensor_fsm_pin_metadata()

                metadata_path.write_text("{}\n", encoding="utf-8")
                with self.assertRaisesRegex(mosaico_build.BuildError, "SHA-256"):
                    mosaico_build._load_touch_sensor_fsm_pin_metadata()

    def test_idf_component_manager_serializes_local_override_to_component_path(self):
        python_env_root = mosaico_build.CACHE_ROOT / "idf-tools/python_env"
        interpreters = sorted(python_env_root.glob("*/bin/python"))
        if len(interpreters) != 1:
            self.skipTest("isolated IDF Python environment is not installed")
        with tempfile.TemporaryDirectory(prefix="mosaico-local-source-lock-test-") as tmp_text:
            root = Path(tmp_text).resolve()
            component = root / "source/vendor/touch_sensor_fsm"
            component.mkdir(parents=True)
            (root / "source/main").mkdir(parents=True)
            (root / "source/main/idf_component.yml").write_text(
                'dependencies:\n  espressif/touch_sensor_fsm:\n'
                '    version: "==0.9.0"\n    override_path: "../vendor/touch_sensor_fsm"\n',
                encoding="utf-8",
            )
            (component / "CMakeLists.txt").write_text("idf_component_register()\n", encoding="utf-8")
            (component / "idf_component.yml").write_text("version: 0.9.0\ntargets: [esp32s31]\n", encoding="utf-8")
            lock_path = root / "source/dependencies.lock"
            script = """\
import json, sys
from pathlib import Path
from idf_component_tools.manifest import SolvedComponent, SolvedManifest
from idf_component_tools.lock.manager import LockFile
from idf_component_tools.manager import ManifestManager
from idf_component_tools.sources import Source
component_path, lock_path, manifest_path = sys.argv[1:]
name = 'espressif/touch_sensor_fsm'
manager = ManifestManager(Path(manifest_path).parent, 'main')
source = Source.from_dependency(name, override_path='../vendor/touch_sensor_fsm', manifest_manager=manager)
component = SolvedComponent(name=name, version='0.9.0', source=source, targets=['esp32s31'])
manifest = SolvedManifest(dependencies=[component])
context = {
    'lock_path': Path(lock_path).parent,
    'use_relative_path': True,
}
lock = LockFile(**manifest.model_dump(context=context)).model_dump(context=context)
download_path = source.download(component, str(Path(lock_path).parent / 'managed_components' / 'espressif__touch_sensor_fsm'))
print(json.dumps({'source': lock['dependencies'][name]['source'], 'download_path': download_path}))
"""
            result = subprocess.run(
                [str(interpreters[0]), "-c", script, str(component), str(lock_path),
                 str(root / "source/main/idf_component.yml")],
                check=False, capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            serialized = json.loads(result.stdout)
            source = serialized["source"]
            self.assertEqual(source["type"], "local")
            self.assertEqual(source["path"], "vendor/touch_sensor_fsm")
            self.assertEqual(serialized["download_path"], str(component))

    def test_local_dependency_validator_rejects_tampered_tree_and_wrong_lock(self):
        interpreters = sorted((mosaico_build.CACHE_ROOT / "idf-tools/python_env").glob("*/bin/python"))
        cached = mosaico_build.CACHE_ROOT / "idf-component-cache" / mosaico_build.TOUCH_SENSOR_FSM_CACHE_RELATIVE
        if len(interpreters) != 1 or not cached.is_dir():
            self.skipTest("isolated IDF tools and verified component cache are not installed")
        with tempfile.TemporaryDirectory(prefix="mosaico-local-integrity-test-") as temporary:
            source = Path(temporary).resolve() / "source"
            component = source / "vendor/touch_sensor_fsm"
            shutil.copytree(cached, component)
            (source / "main").mkdir()
            manifest = source / "main/idf_component.yml"
            manifest.write_text(
                'dependencies:\n  espressif/touch_sensor_fsm:\n'
                '    version: "==0.9.0"\n    override_path: "../vendor/touch_sensor_fsm"\n',
                encoding="utf-8",
            )
            lock = source / "dependencies.lock"
            fixture = """\
import sys, yaml
from pathlib import Path
from idf_component_tools.manifest import SolvedComponent, SolvedManifest
from idf_component_tools.lock.manager import LockFile
from idf_component_tools.manager import ManifestManager
from idf_component_tools.sources import Source
component_path, lock_path = map(Path, sys.argv[1:])
dependency = 'espressif/touch_sensor_fsm'
manager = ManifestManager(lock_path.parent / 'main', 'main')
component = SolvedComponent(name=dependency, version='0.9.0', targets=['esp32s31'],
    source=Source.from_dependency(dependency, override_path='../vendor/touch_sensor_fsm',
                                  manifest_manager=manager))
context = {'lock_path': lock_path.parent, 'use_relative_path': True}
solved = SolvedManifest(dependencies=[component])
data = LockFile(**solved.model_dump(context=context)).model_dump(context=context, exclude_none=True)
lock_path.write_text(yaml.safe_dump(data), encoding='utf-8')
"""
            prepared = subprocess.run(
                [str(interpreters[0]), "-c", fixture, str(component), str(lock)],
                capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(prepared.returncode, 0, prepared.stderr)
            command = mosaico_build._touch_sensor_fsm_validator_command(
                interpreters[0], manifest, lock, component,
            )

            def validate():
                return subprocess.run(command, capture_output=True, text=True, timeout=10)

            correct = validate()
            self.assertEqual(correct.returncode, 0, correct.stderr)
            original_lock = lock.read_text(encoding="utf-8")
            lock.write_text(original_lock.replace("vendor/touch_sensor_fsm", "main"), encoding="utf-8")
            self.assertNotEqual(validate().returncode, 0, "an unrelated local path must be rejected")
            lock.write_text(original_lock.replace("0.9.0", "0.9.1"), encoding="utf-8")
            self.assertNotEqual(validate().returncode, 0, "the wrong local version must be rejected")
            lock.write_text(original_lock, encoding="utf-8")
            implementation = component / "touch_sensor_fsm.c"
            implementation.write_bytes(implementation.read_bytes() + b"\n/* modified fixture */\n")
            self.assertNotEqual(validate().returncode, 0, "modified dependency code must fail integrity validation")

    def test_touch_sensor_pin_preserves_successful_and_legacy_failed_builds(self):
        for status, message in (
            ("succeeded", "after this build ID succeeded"),
            ("failed", "use a new build ID"),
        ):
            with self.subTest(status=status):
                context = Mock()
                context.root = Path("/tmp/mosaico-build-test-root")
                context.manifest = {"stages": {"build": {"status": status}}}
                with self.assertRaisesRegex(mosaico_build.BuildError, message):
                    mosaico_build.ensure_touch_sensor_fsm_dependency_pin(
                        context, Path("/unused/source"),
                    )
                context.save.assert_not_called()

    def touch_sensor_policy(self):
        _, metadata_sha256 = mosaico_build._load_touch_sensor_fsm_pin_metadata()
        return {
            "component": mosaico_build.TOUCH_SENSOR_FSM_COMPONENT,
            "version": mosaico_build.TOUCH_SENSOR_FSM_VERSION,
            "component_hash": mosaico_build.TOUCH_SENSOR_FSM_COMPONENT_HASH,
            "resolution_source": "local",
            "local_source_path": mosaico_build.TOUCH_SENSOR_FSM_OVERRIDE_PATH,
            "cache_source_path": mosaico_build.TOUCH_SENSOR_FSM_CACHE_SOURCE_PATH,
            "cache_source_access": "shared_read_only",
            "metadata_file": mosaico_build.TOUCH_SENSOR_FSM_PIN_METADATA.as_posix(),
            "metadata_sha256": metadata_sha256,
            "idf_commit": mosaico_build.IDF_COMMIT,
            "target": mosaico_build.TARGET,
        }

    def prepare_touch_sensor_pin_fixture(self, root, *, lock_bytes=None):
        source = root / "source"
        (source / "main").mkdir(parents=True)
        manifest_path = source / "main/idf_component.yml"
        manifest_path.write_text(
            f'dependencies:\n  {mosaico_build.TOUCH_SENSOR_FSM_COMPONENT}: '
            f'"=={mosaico_build.TOUCH_SENSOR_FSM_VERSION}"\n',
            encoding="utf-8",
        )
        lockfile = source / "dependencies.lock"
        if lock_bytes is not None:
            lockfile.write_bytes(lock_bytes)
        context = Mock()
        context.root = root.resolve()
        context.manifest = {"stages": {}, "paths": {}}
        context.save = Mock()
        return source, lockfile, context

    def test_touch_sensor_pin_accepts_local_override_without_dependency_lock(self):
        with tempfile.TemporaryDirectory(prefix="mosaico-touch-no-lock-test-") as tmp_text:
            source, lockfile, context = self.prepare_touch_sensor_pin_fixture(Path(tmp_text))
            context.run = Mock()
            with patch.object(mosaico_build, "_idf_python_for_manager", return_value=Path("/idf/python")), \
                    patch.object(
                        mosaico_build, "_touch_sensor_fsm_cached_component",
                        return_value=Path(tmp_text) / "cache-component",
                    ), \
                    patch.object(
                        mosaico_build, "_touch_sensor_fsm_vendor_component",
                        return_value=(Path(tmp_text) / "cache-component", Path(tmp_text) / "vendor/touch_sensor_fsm"),
                    ), \
                    patch.object(
                        mosaico_build, "_read_touch_sensor_fsm_state",
                        side_effect=[{"requirement": None}, {
                            "requirement": {
                                "version": f"=={mosaico_build.TOUCH_SENSOR_FSM_VERSION}",
                                "override_path": mosaico_build.TOUCH_SENSOR_FSM_OVERRIDE_PATH,
                            },
                        }],
                    ):
                pin = mosaico_build.ensure_touch_sensor_fsm_dependency_pin(context, source)

            self.assertFalse(lockfile.exists())
            self.assertEqual(context.run.call_count, 3)
            self.assertNotIn("add-dependency", repr(context.run.call_args_list))
            self.assertEqual(pin["resolution_source"], "local")
            self.assertEqual(pin["previous_dependency_lock_state"], "not_present")
            self.assertIsNone(pin["previous_dependency_lock_sha256"])
            self.assertEqual(pin["input_dependency_lock_state"], "not_present")
            self.assertIsNone(pin["input_dependency_lock_sha256"])
            self.assertEqual(
                context.manifest["component_dependency_pin_inputs"][mosaico_build.TOUCH_SENSOR_FSM_COMPONENT],
                {"state": "not_present", "sha256": None},
            )

    def test_touch_sensor_pin_rejects_dependency_lock_symlink(self):
        with tempfile.TemporaryDirectory(prefix="mosaico-touch-lock-symlink-test-") as tmp_text:
            root = Path(tmp_text)
            source, lockfile, context = self.prepare_touch_sensor_pin_fixture(root)
            target = root / "outside-lock"
            target.write_text("not a lock\n", encoding="utf-8")
            lockfile.symlink_to(target)
            with self.assertRaisesRegex(mosaico_build.BuildError, "lockfile is unsafe"):
                mosaico_build.ensure_touch_sensor_fsm_dependency_pin(context, source)

    def test_touch_sensor_pin_reentry_preserves_original_lock_sha(self):
        with tempfile.TemporaryDirectory(prefix="mosaico-touch-lock-reentry-test-") as tmp_text:
            source, lockfile, context = self.prepare_touch_sensor_pin_fixture(
                Path(tmp_text), lock_bytes=b"original input lock\n",
            )
            original_sha = hashlib.sha256(b"original input lock\n").hexdigest()
            with patch.object(mosaico_build, "_idf_python_for_manager", return_value=Path("/idf/python")), \
                    patch.object(
                        mosaico_build, "_touch_sensor_fsm_cached_component",
                        return_value=Path("/cache/component"),
                    ), \
                    patch.object(
                        mosaico_build, "_touch_sensor_fsm_vendor_component",
                        return_value=(Path("/cache/component"), Path("/source/vendor/touch_sensor_fsm")),
                    ), \
                    patch.object(
                        mosaico_build, "_read_touch_sensor_fsm_state",
                        return_value={"requirement": {
                            "version": f"=={mosaico_build.TOUCH_SENSOR_FSM_VERSION}",
                            "override_path": mosaico_build.TOUCH_SENSOR_FSM_OVERRIDE_PATH,
                        }},
                    ):
                first_pin = mosaico_build.ensure_touch_sensor_fsm_dependency_pin(context, source)
                lockfile.write_bytes(b"new generated lock\n")
                pin = mosaico_build.ensure_touch_sensor_fsm_dependency_pin(context, source)

            self.assertEqual(first_pin["previous_dependency_lock_sha256"], original_sha)
            self.assertEqual(
                hashlib.sha256(lockfile.read_bytes()).hexdigest(),
                hashlib.sha256(b"new generated lock\n").hexdigest(),
            )
            self.assertEqual(pin["previous_dependency_lock_state"], "present")
            self.assertEqual(pin["previous_dependency_lock_sha256"], original_sha)
            self.assertEqual(pin["input_dependency_lock_sha256"], original_sha)

    def test_failed_touch_sensor_configure_reentry_accepts_recorded_policy_without_lock(self):
        with tempfile.TemporaryDirectory(prefix="mosaico-touch-failed-no-lock-test-") as tmp_text:
            source, lockfile, context = self.prepare_touch_sensor_pin_fixture(Path(tmp_text))
            context.manifest["stages"]["build"] = {"status": "failed"}
            context.manifest["component_dependency_pin_policy"] = self.touch_sensor_policy()
            with patch.object(mosaico_build, "_idf_python_for_manager", return_value=Path("/idf/python")), \
                    patch.object(
                        mosaico_build, "_touch_sensor_fsm_cached_component",
                        return_value=Path("/cache/component"),
                    ), \
                    patch.object(
                        mosaico_build, "_touch_sensor_fsm_vendor_component",
                        return_value=(Path("/cache/component"), Path("/source/vendor/touch_sensor_fsm")),
                    ), \
                    patch.object(
                        mosaico_build, "_read_touch_sensor_fsm_state",
                        return_value={"requirement": {
                            "version": f"=={mosaico_build.TOUCH_SENSOR_FSM_VERSION}",
                            "override_path": mosaico_build.TOUCH_SENSOR_FSM_OVERRIDE_PATH,
                        }},
                    ) as read_state:
                pin = mosaico_build.ensure_touch_sensor_fsm_dependency_pin(context, source)

            self.assertFalse(lockfile.exists())
            self.assertEqual(pin["previous_dependency_lock_state"], "not_present")
            self.assertIsNone(pin["previous_dependency_lock_sha256"])
            self.assertEqual(read_state.call_count, 2)

    def test_failed_configure_records_missing_lock_without_masking_original_error(self):
        with tempfile.TemporaryDirectory(prefix="mosaico-touch-observe-no-lock-test-") as tmp_text:
            source = Path(tmp_text) / "source"
            source.mkdir()
            context = Mock()
            context.manifest = {"stages": {"tools": {"status": "succeeded"}}}
            context.save = Mock()
            pin = {
                "previous_dependency_lock_state": "not_present",
                "previous_dependency_lock_sha256": None,
                "input_dependency_lock_state": "not_present",
                "input_dependency_lock_sha256": None,
            }
            context.run.side_effect = mosaico_build.BuildError("configure failed before lock creation")
            with patch.object(mosaico_build, "require_source", return_value=source), \
                    patch.object(mosaico_build, "ensure_touch_sensor_fsm_dependency_pin", return_value=pin), \
                    patch.object(
                        mosaico_build, "idf_shell_command", return_value=(
                            ["idf.py", "bmgr", "-c", "./boards", "-b", "esp_mosaico"], {},
                        ),
                    ):
                with self.assertRaisesRegex(
                    mosaico_build.BuildError, "configure failed before lock creation",
                ):
                    mosaico_build.run_configure(context)

            recorded = context.manifest["component_dependency_pins"][
                mosaico_build.TOUCH_SENSOR_FSM_COMPONENT
            ]
            self.assertEqual(recorded["resolved_dependency_lock_state"], "not_present")
            self.assertIsNone(recorded["resolved_dependency_lock_sha256"])

    def test_configure_reconfigures_project_before_verifying_resolved_lock(self):
        with tempfile.TemporaryDirectory(prefix="mosaico-configure-reconfigure-lock-test-") as tmp_text:
            source = Path(tmp_text) / "source"
            source.mkdir()
            lockfile = source / "dependencies.lock"
            context = Mock()
            context.manifest = {
                "stages": {"tools": {"status": "succeeded"}},
                "paths": {},
            }
            context.save = Mock()
            events = []

            def resolve_project_lock(command, **_kwargs):
                if command[-1] == "esp_mosaico":
                    self.assertFalse(lockfile.exists(), "bmgr must not be treated as project lock resolution")
                    events.append("bmgr")
                elif command[-1] == "reconfigure":
                    events.append("reconfigure")
                    lockfile.write_text("project lock\n", encoding="utf-8")

            context.run.side_effect = resolve_project_lock
            pin = {"status": "resolving"}

            def verify_resolved_lock(_ctx, _source, observed):
                self.assertTrue(lockfile.is_file())
                self.assertEqual(lockfile.read_text(encoding="utf-8"), "project lock\n")
                events.append("verify")
                return observed

            with patch.object(mosaico_build, "require_source", return_value=source), \
                    patch.object(mosaico_build, "ensure_touch_sensor_fsm_dependency_pin", return_value=pin), \
                    patch.object(
                        mosaico_build, "idf_shell_command",
                        side_effect=lambda _ctx, args, _source: (["idf.py", *args], {}),
                    ), \
                    patch.object(
                        mosaico_build, "verify_touch_sensor_fsm_dependency",
                        side_effect=verify_resolved_lock,
                    ):
                mosaico_build.run_configure(context)

            self.assertEqual(events, ["bmgr", "reconfigure", "verify"])
            self.assertEqual(context.run.call_count, 2)
            self.assertEqual(context.run.call_args_list[0].args[0], [
                "idf.py", "bmgr", "-c", "./boards", "-b", "esp_mosaico",
            ])
            self.assertEqual(context.run.call_args_list[1].args[0], ["idf.py", "reconfigure"])
            recorded = context.manifest["component_dependency_pins"][
                mosaico_build.TOUCH_SENSOR_FSM_COMPONENT
            ]
            self.assertEqual(recorded["resolved_dependency_lock_state"], "present")
            self.assertEqual(
                recorded["resolved_dependency_lock_sha256"],
                hashlib.sha256(b"project lock\n").hexdigest(),
            )
            self.assertEqual(context.manifest["stages"]["configure"]["status"], "succeeded")

    def test_configure_records_changed_lock_when_project_reconfigure_fails(self):
        with tempfile.TemporaryDirectory(prefix="mosaico-configure-reconfigure-fail-lock-test-") as tmp_text:
            source = Path(tmp_text) / "source"
            source.mkdir()
            lockfile = source / "dependencies.lock"
            lockfile.write_text("old project lock\n", encoding="utf-8")
            context = Mock()
            context.manifest = {"stages": {"tools": {"status": "succeeded"}}}
            context.save = Mock()
            pin = {
                "input_dependency_lock_state": "present",
                "input_dependency_lock_sha256": hashlib.sha256(b"old project lock\n").hexdigest(),
            }

            def fail_reconfigure(command, **_kwargs):
                if command[-1] == "reconfigure":
                    lockfile.write_text("new project lock\n", encoding="utf-8")
                    raise mosaico_build.BuildError("project reconfigure failed")

            context.run.side_effect = fail_reconfigure
            with patch.object(mosaico_build, "require_source", return_value=source), \
                    patch.object(mosaico_build, "ensure_touch_sensor_fsm_dependency_pin", return_value=pin), \
                    patch.object(
                        mosaico_build, "idf_shell_command",
                        side_effect=lambda _ctx, args, _source: (["idf.py", *args], {}),
                    ):
                with self.assertRaisesRegex(mosaico_build.BuildError, "project reconfigure failed"):
                    mosaico_build.run_configure(context)

            recorded = context.manifest["component_dependency_pins"][
                mosaico_build.TOUCH_SENSOR_FSM_COMPONENT
            ]
            self.assertEqual(recorded["status"], "resolving")
            self.assertEqual(recorded["resolved_dependency_lock_state"], "present")
            self.assertEqual(
                recorded["resolved_dependency_lock_sha256"],
                hashlib.sha256(b"new project lock\n").hexdigest(),
            )
            self.assertNotIn("configure", context.manifest.get("stages", {}))
            self.assertEqual(context.run.call_count, 2)

    def test_touch_sensor_verification_still_requires_dependency_lock(self):
        with tempfile.TemporaryDirectory(prefix="mosaico-touch-verify-no-lock-test-") as tmp_text:
            source, _lockfile, context = self.prepare_touch_sensor_pin_fixture(Path(tmp_text))
            context.manifest["component_dependency_pin_policy"] = self.touch_sensor_policy()
            with self.assertRaisesRegex(mosaico_build.BuildError, "required dependency input"):
                mosaico_build.verify_touch_sensor_fsm_dependency(context, source)

    def test_idf_python_accepts_virtualenv_python_symlink_and_rejects_nonvenv(self):
        with tempfile.TemporaryDirectory(prefix="mosaico-idf-python-test-") as tmp_text:
            cache_root = Path(tmp_text)
            tools_root = cache_root / "idf-tools"
            environment_root = tools_root / "python_env" / "fixture-env"
            subprocess.run(
                [sys.executable, "-m", "venv", str(environment_root)],
                check=True, capture_output=True, text=True,
            )
            interpreter = environment_root / "bin/python"
            self.assertTrue(interpreter.is_symlink())
            context = Mock()
            context.manifest = {"paths": {"idf_tools": str(tools_root)}}
            context.remaining.return_value = 5

            with patch.object(mosaico_build, "CACHE_ROOT", cache_root):
                self.assertEqual(mosaico_build._idf_python_for_manager(context), interpreter)
                wrong_identity = json.dumps({
                    "prefix": str(Path(sys.prefix).resolve()),
                    "base_prefix": str(Path(sys.base_prefix).resolve()),
                    "executable": str(interpreter.resolve()),
                })
                probe_result = subprocess.CompletedProcess(
                    args=[str(interpreter)], returncode=0, stdout=wrong_identity, stderr="",
                )
                with patch.object(mosaico_build.subprocess, "run", return_value=probe_result):
                    with self.assertRaisesRegex(mosaico_build.BuildError, "not the expected isolated"):
                        mosaico_build._idf_python_for_manager(context)

    def test_repair_component_cli_requires_only_the_single_supported_identity(self):
        with self.assertRaises(SystemExit):
            mosaico_build.main(["repair-component"])
        with self.assertRaises(SystemExit):
            mosaico_build.parser().parse_args([
                "repair-component", "--component", "espressif/another-component"
            ])
        args = mosaico_build.parser().parse_args([
            "repair-component", "--component", mosaico_build.REPAIR_COMPONENT,
            "--build-id", "fixture-build", "--session-id", "fixture-session",
            "--budget-seconds", "30",
        ])
        self.assertEqual(args.stage, "repair-component")
        self.assertEqual(args.component, mosaico_build.REPAIR_COMPONENT)
        self.assertEqual(args.budget_seconds, 30)

    def test_repair_component_rejects_complete_integrity_metadata(self):
        cache_root, source, managed, _cached, _sibling, context = self.make_component_repair_fixture()
        (managed / ".component_hash").write_text("metadata\n", encoding="utf-8")
        (managed / "CHECKSUMS.json").write_text("{}\n", encoding="utf-8")
        with patch.object(mosaico_build, "CACHE_ROOT", cache_root), \
                patch.object(mosaico_build, "require_source", return_value=source):
            with self.assertRaisesRegex(mosaico_build.BuildError, "both component integrity metadata files"):
                mosaico_build.run_repair_component(context, mosaico_build.REPAIR_COMPONENT)
        context.run.assert_not_called()
        self.assertTrue(managed.is_dir())

    def test_repair_component_rejects_symlinked_component_paths(self):
        cache_root, source, managed, _cached, _sibling, context = self.make_component_repair_fixture()
        outside = source / "outside-component"
        outside.mkdir()
        (outside / "idf_component.yml").write_text("version: 1.2.1\n", encoding="utf-8")
        managed.rename(source / "managed-original")
        managed.symlink_to(outside, target_is_directory=True)
        with patch.object(mosaico_build, "CACHE_ROOT", cache_root), \
                patch.object(mosaico_build, "require_source", return_value=source):
            with self.assertRaisesRegex(mosaico_build.BuildError, "symlink or non-regular"):
                mosaico_build.run_repair_component(context, mosaico_build.REPAIR_COMPONENT)
        context.run.assert_not_called()
        self.assertTrue((source / "managed-original" / "component.c").is_file())

    def test_repair_component_rejects_out_of_cache_paths_and_wrong_identity(self):
        cache_root, source, managed, _cached, _sibling, context = self.make_component_repair_fixture()
        with self.assertRaisesRegex(mosaico_build.BuildError, "only supports"):
            mosaico_build.run_repair_component(context, "espressif/other")
        context.manifest["paths"]["idf_component_cache"] = str(Path(cache_root).parent / "outside-cache")
        with patch.object(mosaico_build, "CACHE_ROOT", cache_root), \
                patch.object(mosaico_build, "require_source", return_value=source):
            with self.assertRaisesRegex(mosaico_build.BuildError, "outside this driver's private cache"):
                mosaico_build.run_repair_component(context, mosaico_build.REPAIR_COMPONENT)
        context.run.assert_not_called()
        self.assertTrue(managed.is_dir())

    def test_repair_component_does_not_move_when_official_hash_validation_fails(self):
        cache_root, source, managed, _cached, _sibling, context = self.make_component_repair_fixture()
        context.run.side_effect = mosaico_build.BuildError("component hash mismatch")
        with patch.object(mosaico_build, "CACHE_ROOT", cache_root), \
                patch.object(mosaico_build, "require_source", return_value=source):
            with self.assertRaisesRegex(mosaico_build.BuildError, "hash mismatch"):
                mosaico_build.run_repair_component(context, mosaico_build.REPAIR_COMPONENT)
        self.assertTrue((managed / "component.c").is_file())
        self.assertFalse((cache_root / "component-quarantine").exists())

    def test_repair_component_validates_and_atomically_quarantines_only_incomplete_copy(self):
        cache_root, source, managed, cached, sibling, context = self.make_component_repair_fixture()
        with patch.object(mosaico_build, "CACHE_ROOT", cache_root), \
                patch.object(mosaico_build, "require_source", return_value=source):
            mosaico_build.run_repair_component(context, mosaico_build.REPAIR_COMPONENT)

        self.assertEqual(context.run.call_count, 1)
        argv = context.run.call_args.args[0]
        self.assertIn("from idf_component_tools.hash_tools.validate import validate_hash_eq_hashdir", argv[2])
        self.assertIn("https://components.espressif.com/", argv)
        self.assertIn(mosaico_build.REPAIR_COMPONENT_HASH, argv)
        self.assertIn(str(cached), argv)
        self.assertFalse(managed.exists())
        quarantine_root = cache_root / "component-quarantine" / context.build_id
        quarantine_dirs = list(quarantine_root.iterdir())
        self.assertEqual(len(quarantine_dirs), 1)
        quarantine_dir = quarantine_dirs[0]
        preserved = quarantine_dir / mosaico_build.REPAIR_COMPONENT_DIR
        self.assertEqual((preserved / "component.c").read_bytes(), b"component data\n")
        record = json.loads((quarantine_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(record["status"], "quarantined")
        self.assertEqual(record["source"], str(managed))
        self.assertEqual(record["destination"], str(preserved))
        self.assertEqual(record["missing_metadata"], [".component_hash", "CHECKSUMS.json"])
        self.assertEqual(record["component_hash"], mosaico_build.REPAIR_COMPONENT_HASH)
        self.assertEqual(record["version"], mosaico_build.REPAIR_COMPONENT_VERSION)
        self.assertEqual((sibling / "keep.txt").read_text(encoding="utf-8"), "leave me\n")
        self.assertEqual(context.manifest["stages"]["repair-component"]["status"], "succeeded")

    def test_sources_stage_is_repeatable_with_real_temporary_git_checkouts(self):
        with tempfile.TemporaryDirectory(prefix="mosaico-driver-test-") as tmp_text:
            tmp = Path(tmp_text)
            upstream = tmp / "upstream"
            upstream.mkdir()
            git("init", "-q", cwd=upstream)
            git("config", "user.email", "test@example.invalid", cwd=upstream)
            git("config", "user.name", "Build Driver Test", cwd=upstream)
            source_file = upstream / "components/mosaic_ui/mosaic_ui.c"
            source_file.parent.mkdir(parents=True)
            source_file.write_text("/* upstream */\n", encoding="utf-8")
            for relative in ("main/main.c", "main/CMakeLists.txt",
                             "components/http_server/http_server_utils.c",
                             "components/http_server/http_server_files_api.c",
                             "components/display_service/include/display_service.h",
                             "components/display_service/src/display_service.c"):
                original = upstream / relative
                original.parent.mkdir(parents=True, exist_ok=True)
                original.write_text("/* upstream boot integration */\n", encoding="utf-8")
            for relative in mosaico_build.IDF_REQUIREMENT_FILES:
                requirement = upstream / relative
                requirement.parent.mkdir(parents=True, exist_ok=True)
                requirement.write_text('dependencies:\n  idf: ">=6.2"\n', encoding="utf-8")
            git("add", "-A", cwd=upstream)
            git("commit", "-qm", "upstream fixture", cwd=upstream)
            source_commit = git("rev-parse", "HEAD", cwd=upstream)
            git("remote", "add", "origin", mosaico_build.UPSTREAM_URL, cwd=upstream)

            firmware = tmp / "firmware"
            snapshot = firmware / "esp-mosaico-claw"
            policy = snapshot / "components/mosaic_ui/mosaic_charging_screen_policy.h"
            policy.parent.mkdir(parents=True)
            (snapshot / "components/mosaic_ui/mosaic_ui.c").write_text(
                "/* charging behavior patch */\n", encoding="utf-8"
            )
            policy.write_text("/* policy header */\n", encoding="utf-8")
            for relative in mosaico_build.PATCH_FILES[2:]:
                local = snapshot / relative
                local.parent.mkdir(parents=True, exist_ok=True)
                local.write_text("/* explicit boot overlay: " + relative + " */\n", encoding="utf-8")
            (firmware / "upstream.json").write_text(json.dumps({
                "url": mosaico_build.UPSTREAM_URL,
                "commit": source_commit,
                "submodules_not_populated": {},
            }), encoding="utf-8")
            cache = firmware / ".build-cache"

            overrides = (
                patch.object(mosaico_build, "FIRMWARE_ROOT", firmware),
                patch.object(mosaico_build, "SNAPSHOT_ROOT", snapshot),
                patch.object(mosaico_build, "CACHE_ROOT", cache),
                patch.object(mosaico_build, "UPSTREAM_COMMIT", source_commit),
                patch.object(mosaico_build, "LOCAL_UPSTREAM_CACHE", upstream),
                patch.object(mosaico_build, "validate_upstream_local_cache", return_value=True),
            )
            with overrides[0], overrides[1], overrides[2], overrides[3], overrides[4], overrides[5]:
                context = mosaico_build.BuildContext("fixture-build", 30, "fixture-session")
                mosaico_build.run_sources(context)
                prepared = context.root / "source"
                self.assertEqual(git("rev-parse", "HEAD", cwd=prepared), source_commit)
                self.assertEqual(
                    mosaico_build.sha256_file(prepared / "components/mosaic_ui/mosaic_ui.c"),
                    mosaico_build.sha256_file(snapshot / "components/mosaic_ui/mosaic_ui.c"),
                )
                self.assertEqual(
                    mosaico_build.sha256_file(prepared / "components/mosaic_ui/mosaic_charging_screen_policy.h"),
                    mosaico_build.sha256_file(policy),
                )
                first_status = git("status", "--porcelain=v1", "--untracked-files=all", cwd=prepared)
                self.assertIn("components/mosaic_ui/mosaic_ui.c", first_status)
                self.assertIn("components/mosaic_ui/mosaic_charging_screen_policy.h", first_status)
                for relative in mosaico_build.PATCH_FILES:
                    self.assertIn(relative, first_status)
                    self.assertEqual(mosaico_build.sha256_file(prepared / relative),
                                     mosaico_build.sha256_file(snapshot / relative))

                mosaico_build.run_sources(context)
                self.assertEqual(
                    git("status", "--porcelain=v1", "--untracked-files=all", cwd=prepared),
                    first_status,
                )
                self.assertEqual(context.manifest["stages"]["sources"]["status"], "succeeded")

    def test_mcpwm_sdk_backport_applies_once_and_skips_verified_postimage(self):
        fixture = self.make_mcpwm_patch_fixture()
        context = fixture["context"]
        with fixture["overrides"]:
            first = mosaico_build.apply_mcpwm_sdk_backport(context)
            self.assertEqual(first["status"], "applied")
            self.assertEqual(first["session_id"], "fixture-session")
            self.assertEqual(context.run.call_count, 2)
            self.assertEqual(context.run.call_args_list[0].args[0][1:3], ["apply", "--check"])
            self.assertEqual(context.run.call_args_list[1].args[0][1], "apply")
            for relative, expected in fixture["patch_hashes"].items():
                self.assertEqual(
                    mosaico_build.sha256_file(fixture["idf"] / relative),
                    expected["postimage_sha256"],
                )

            second = mosaico_build.apply_mcpwm_sdk_backport(context)
            self.assertEqual(second["status"], "already_present")
            self.assertEqual(context.run.call_count, 2)
            self.assertEqual(context.manifest["mcpwm_sdk_backport"]["session_id"], "fixture-session")

    def test_mcpwm_sdk_backport_rejects_patch_and_sdk_tampering(self):
        patch_fixture = self.make_mcpwm_patch_fixture()
        patch_fixture["patch_path"].write_text(
            patch_fixture["patch_path"].read_text(encoding="utf-8") + "# tampered\n",
            encoding="utf-8",
        )
        with patch_fixture["overrides"]:
            with self.assertRaisesRegex(mosaico_build.BuildError, "patch SHA-256"):
                mosaico_build.apply_mcpwm_sdk_backport(patch_fixture["context"])
        patch_fixture["context"].run.assert_not_called()

        sdk_fixture = self.make_mcpwm_patch_fixture()
        sdk_fixture["source"].write_bytes(b"tampered SDK source\n")
        with sdk_fixture["overrides"]:
            with self.assertRaisesRegex(mosaico_build.BuildError, "mixed or differ"):
                mosaico_build.apply_mcpwm_sdk_backport(sdk_fixture["context"])
        sdk_fixture["context"].run.assert_not_called()

    def test_mcpwm_sdk_backport_rejects_mixed_preimage_and_postimage(self):
        fixture = self.make_mcpwm_patch_fixture()
        fixture["header"].write_bytes(
            fixture["after"]["components/esp_driver_mcpwm/include/driver/mcpwm_timer.h"]
        )
        with fixture["overrides"]:
            with self.assertRaisesRegex(mosaico_build.BuildError, "mixed or differ"):
                mosaico_build.apply_mcpwm_sdk_backport(fixture["context"])
        fixture["context"].run.assert_not_called()
        self.assertEqual(
            fixture["source"].read_bytes(),
            fixture["before"]["components/esp_driver_mcpwm/src/mcpwm_timer.c"],
        )

    def test_run_build_verifies_dependency_before_sdk_patch_and_firmware_build(self):
        with tempfile.TemporaryDirectory(prefix="mosaico-build-pin-test-") as tmp_text:
            source = Path(tmp_text) / "source"
            source.mkdir()
            (source / "dependencies.lock").write_text("fixture lock\n", encoding="utf-8")
            context = Mock()
            context.manifest = {"stages": {"configure": {"status": "succeeded"}}}
            events = []
            context.run.side_effect = lambda *_args, **_kwargs: events.append("idf")
            with patch.object(mosaico_build, "require_source", return_value=source), \
                patch.object(
                    mosaico_build, "ensure_touch_sensor_fsm_dependency_pin",
                    side_effect=lambda *_args: (events.append("pin") or {}),
                ), \
                patch.object(
                    mosaico_build, "verify_touch_sensor_fsm_dependency",
                    side_effect=lambda *_args: events.append("verify"),
                ), \
                patch.object(
                    mosaico_build, "apply_mcpwm_sdk_backport",
                    side_effect=lambda _ctx: events.append("sdk-patch"),
                ), \
                patch.object(
                    mosaico_build, "idf_shell_command",
                    side_effect=lambda _ctx, args, _source: (["idf.py", *args], {}),
                ):
                mosaico_build.run_build(context)
            self.assertEqual(events, ["pin", "idf", "verify", "sdk-patch", "idf"])
            self.assertEqual(context.run.call_args_list[0].args[0], ["idf.py", "reconfigure"])
            self.assertEqual(context.run.call_args_list[1].args[0], ["idf.py", "-j", "4", "build"])
            self.assertEqual(context.manifest["stages"]["build"]["status"], "succeeded")

    def test_run_build_records_new_lock_even_when_reconfigure_fails(self):
        with tempfile.TemporaryDirectory(prefix="mosaico-touch-lock-observation-test-") as tmp_text:
            source = Path(tmp_text) / "source"
            source.mkdir()
            lockfile = source / "dependencies.lock"
            lockfile.write_text("old lock\n", encoding="utf-8")
            context = Mock()
            context.manifest = {"stages": {"configure": {"status": "succeeded"}}}
            context.save = Mock()
            pin = {
                "previous_dependency_lock_sha256": "a" * 64,
                "previous_locked_version": "0.9.1",
                "previous_locked_component_hash": "b" * 64,
                "input_dependency_lock_sha256": hashlib.sha256(b"old lock\n").hexdigest(),
            }

            def fail_reconfigure(*_args, **_kwargs):
                lockfile.write_text("new lock\n", encoding="utf-8")
                raise mosaico_build.BuildError("reconfigure failed")

            context.run.side_effect = fail_reconfigure
            with patch.object(mosaico_build, "require_source", return_value=source), \
                    patch.object(
                        mosaico_build, "ensure_touch_sensor_fsm_dependency_pin", return_value=pin,
                    ), \
                    patch.object(
                        mosaico_build, "idf_shell_command", return_value=(["idf.py", "reconfigure"], {}),
                    ):
                with self.assertRaisesRegex(mosaico_build.BuildError, "reconfigure failed"):
                    mosaico_build.run_build(context)

            recorded = context.manifest["component_dependency_pins"][
                mosaico_build.TOUCH_SENSOR_FSM_COMPONENT
            ]
            self.assertEqual(recorded["previous_dependency_lock_sha256"], "a" * 64)
            self.assertEqual(recorded["previous_locked_version"], "0.9.1")
            self.assertEqual(recorded["previous_locked_component_hash"], "b" * 64)
            self.assertEqual(recorded["input_dependency_lock_sha256"], hashlib.sha256(b"old lock\n").hexdigest())
            self.assertEqual(recorded["resolved_dependency_lock_sha256"], hashlib.sha256(b"new lock\n").hexdigest())
            self.assertEqual(recorded["status"], "resolving")

    def test_package_uses_isolated_recovery_manifest_adapter_and_records_provenance(self):
        with tempfile.TemporaryDirectory(prefix="mosaico-package-adapter-test-") as tmp_text:
            root = Path(tmp_text)
            source, build_dir, bundle_manifest, build_files = self.make_package_fixture(root)
            artifacts_root = root / "artifacts"
            backport_record = {
                "session_id": "build-session",
                "status": "applied",
                "idf_commit": mosaico_build.IDF_COMMIT,
                "patch_sha256": mosaico_build.MCPWM_PATCH_SHA256,
                "upstream_reference": {"commit": mosaico_build.MCPWM_PATCH_UPSTREAM_COMMIT},
            }
            context = Mock()
            context.build_id = "package-fixture"
            context.session_id = "package-session"
            context.manifest = {
                "stages": {"build": {"status": "succeeded"}},
                "patch_sha256": {"charging-source": "fixture"},
                "mcpwm_sdk_backport": backport_record,
                "submodules": {},
                "paths": {},
            }
            context.save = Mock()
            seen_package_build_view = []

            def run_official_packager(_argv, *, cwd, env):
                package_view = Path(env["FIRMWARE_BUILD_DIR"])
                seen_package_build_view.append(package_view)
                self.assertEqual(package_view.name, ".package-inputs")
                self.assertEqual(
                    (package_view / "recovery/manifest.json").read_bytes(),
                    bundle_manifest.read_bytes(),
                )
                self.assertFalse((build_dir / "recovery/manifest.json").exists())
                for relative, expected in build_files.items():
                    if relative.startswith("recovery/bundle/"):
                        continue
                    self.assertEqual((package_view / relative).read_bytes(), expected)
                self.assertFalse((package_view / "recovery/bundle/recovery.bin").exists())
                output = Path(env["FIRMWARE_OUTPUT_DIR"])
                output.mkdir(parents=True)
                (output / "official.tar.gz").write_bytes(b"official tar bytes\n")
                (output / "official.json").write_text("{}\n", encoding="utf-8")

            context.run.side_effect = run_official_packager
            collector = mosaico_build.collect_firmware_binary_outputs
            with patch.object(mosaico_build, "require_source", return_value=source), \
                    patch.object(mosaico_build, "ARTIFACTS_ROOT", artifacts_root), \
                    patch.object(mosaico_build, "tools_env", return_value={"IDF_PATH": "/fixture/idf"}), \
                    patch.object(
                        mosaico_build, "verify_touch_sensor_fsm_dependency",
                        return_value={"status": "verified", "component_hash": "fixture"},
                    ), \
                    patch.object(
                        mosaico_build, "collect_firmware_binary_outputs", wraps=collector,
                    ) as collect_outputs:
                mosaico_build.run_package(context)

            self.assertEqual(len(seen_package_build_view), 1)
            self.assertEqual(collect_outputs.call_args.args[0], build_dir)
            artifact_dir = artifacts_root / context.build_id
            manifest = mosaico_build.verify_artifact_manifest(artifact_dir)
            self.assertEqual(manifest["session_id"], "package-session")
            self.assertEqual(manifest["mcpwm_sdk_backport"], backport_record)
            adaptation = manifest["package_input_adaptation"]
            self.assertEqual(adaptation["source_path"], "recovery/bundle/manifest.json")
            self.assertEqual(adaptation["packager_path"], "recovery/manifest.json")
            self.assertEqual(adaptation["manifest_sha256"], mosaico_build.sha256_file(bundle_manifest))
            self.assertEqual(adaptation["build_view"], ".package-inputs")
            self.assertFalse(adaptation["retained_in_artifact"])
            self.assertFalse((artifact_dir / ".package-inputs").exists())
            self.assertEqual(bundle_manifest.read_bytes(), (build_dir / "recovery/bundle/manifest.json").read_bytes())
            self.assertEqual(context.manifest["stages"]["package"]["status"], "succeeded")

    def test_source_idf_constraints_require_v62_for_each_component(self):
        with tempfile.TemporaryDirectory(prefix="mosaico-idf-constraint-test-") as tmp_text:
            source = Path(tmp_text)
            paths = []
            for relative in mosaico_build.IDF_REQUIREMENT_FILES:
                path = source / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('dependencies:\n  idf: ">=6.2"\n', encoding="utf-8")
                paths.append(path)
            mosaico_build.validate_source_idf_constraints(source)
            paths[1].write_text('dependencies:\n  idf: ">=6.1"\n', encoding="utf-8")
            with self.assertRaisesRegex(mosaico_build.BuildError, "must declare exactly"):
                mosaico_build.validate_source_idf_constraints(source)

    def test_tools_stage_checks_source_constraint_before_idf_checkout(self):
        context = Mock()
        with patch.object(mosaico_build, "require_source", return_value=Path("/fixture/source")), \
                patch.object(
                    mosaico_build, "validate_source_idf_constraints",
                    side_effect=mosaico_build.BuildError("requires IDF 6.2"),
                ), \
                patch.object(mosaico_build.BuildContext, "run") as run:
            with self.assertRaisesRegex(mosaico_build.BuildError, "requires IDF 6.2"):
                mosaico_build.run_tools(context)
        run.assert_not_called()

    def test_tools_environment_keeps_all_caches_below_private_cache_root(self):
        with tempfile.TemporaryDirectory(prefix="mosaico-cache-env-test-") as tmp_text:
            cache_root = Path(tmp_text) / ".build-cache"
            context = Mock(root=Path(tmp_text) / "build")
            with patch.object(mosaico_build, "CACHE_ROOT", cache_root):
                env = mosaico_build.tools_env(context)
            for key in ("IDF_TOOLS_PATH", "IDF_COMPONENT_CACHE_PATH", "PIP_CACHE_DIR"):
                self.assertEqual(Path(env[key]).parent, cache_root)

    def test_continue_skips_completed_stages_and_records_completion(self):
        class StubContext:
            def __init__(self):
                self.manifest = {"stages": {
                    name: {"status": "succeeded"}
                    for name in ("sources", "tools", "configure", "build", "package", "inspect")
                }}

            def remaining(self):
                self.fail("continue should not consume budget when all stages are complete")

            def save(self):
                pass

            def fail(self, message):
                raise AssertionError(message)

        context = StubContext()
        mosaico_build.run_continue(context)
        self.assertEqual(context.manifest["stages"]["continue"]["status"], "succeeded")

    def test_continue_uses_one_context_deadline_across_remaining_stages(self):
        class StubContext:
            def __init__(self):
                self.deadline = object()
                self.manifest = {"stages": {"sources": {"status": "succeeded"}}}
                self.deadlines_seen = []

            def remaining(self):
                return 1

            def save(self):
                pass

        context = StubContext()

        def complete_stage(name):
            def run(ctx):
                ctx.deadlines_seen.append(ctx.deadline)
                ctx.manifest["stages"][name] = {"status": "succeeded"}
            return run

        replacements = {
            name: complete_stage(name)
            for name in ("tools", "configure", "build", "package", "inspect")
        }
        with patch.dict(mosaico_build.STAGES, replacements):
            mosaico_build.run_continue(context)
        self.assertEqual(context.deadlines_seen, [context.deadline] * 5)
        self.assertEqual(context.manifest["stages"]["continue"]["status"], "succeeded")

    def test_owned_process_group_is_stopped_after_timeout_or_interrupt(self):
        for failure in (subprocess.TimeoutExpired("fake", 1), KeyboardInterrupt()):
            with self.subTest(failure=type(failure).__name__):
                context = object.__new__(mosaico_build.BuildContext)
                context.remaining = lambda: 1
                process = Mock(pid=12345)
                process.wait.side_effect = [failure, None]
                process.poll.return_value = None
                with patch.object(mosaico_build.subprocess, "Popen", return_value=process), \
                        patch.object(mosaico_build.os, "killpg") as killpg, \
                        patch.object(mosaico_build.time, "monotonic", side_effect=[10, 15]), \
                        patch.object(
                            mosaico_build.subprocess, "run",
                            return_value=subprocess.CompletedProcess([], 0, "", ""),
                        ):
                    expected = mosaico_build.StageTimeout if isinstance(failure, subprocess.TimeoutExpired) else KeyboardInterrupt
                    with self.assertRaises(expected):
                        context.run(["fixture"], cwd=Path("."))
                self.assertGreaterEqual(killpg.call_count, 1)
                self.assertEqual(killpg.call_args_list[0].args, (process.pid, signal.SIGTERM))

    def test_empty_process_group_eperm_does_not_mask_interrupt(self):
        context = object.__new__(mosaico_build.BuildContext)
        context.remaining = lambda: 1
        process = Mock(pid=12345)
        interrupted = mosaico_build.StageInterrupted("received SIGTERM")
        process.wait.side_effect = [interrupted, None]
        empty_ps = subprocess.CompletedProcess([], 0, "", "")
        with patch.object(mosaico_build.subprocess, "Popen", return_value=process), \
                patch.object(mosaico_build.os, "killpg", side_effect=PermissionError()), \
                patch.object(mosaico_build.subprocess, "run", return_value=empty_ps), \
                patch.object(mosaico_build.time, "monotonic", return_value=0):
            with self.assertRaises(mosaico_build.StageInterrupted) as raised:
                context.run(["fixture"], cwd=Path("."))
        self.assertEqual(str(raised.exception), "received SIGTERM")

    def test_live_group_permission_error_is_reported_with_original_interrupt(self):
        context = object.__new__(mosaico_build.BuildContext)
        context.remaining = lambda: 1
        process = Mock(pid=12345)
        process.wait.side_effect = [mosaico_build.StageInterrupted("received SIGTERM"), None]
        live_ps = subprocess.CompletedProcess([], 0, "12345 S\n", "")
        with patch.object(mosaico_build.subprocess, "Popen", return_value=process), \
                patch.object(mosaico_build.os, "killpg", side_effect=PermissionError()), \
                patch.object(mosaico_build.subprocess, "run", return_value=live_ps):
            with self.assertRaises(mosaico_build.StageInterrupted) as raised:
                context.run(["fixture"], cwd=Path("."))
        self.assertIn("received SIGTERM", str(raised.exception))
        self.assertIn("owned process cleanup failed", str(raised.exception))

    def test_real_owned_sleep_process_is_stopped(self):
        process = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            mosaico_build.BuildContext._terminate_process_group(process)
            self.assertIsNotNone(process.poll())
        finally:
            if process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait(timeout=2)


if __name__ == "__main__":
    unittest.main()
