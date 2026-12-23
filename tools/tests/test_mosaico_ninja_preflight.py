"""Real pinned CMake/Ninja fixtures only; never configures the firmware project."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

from tools import mosaico_ninja_preflight as gate

ROOT = Path(__file__).resolve().parents[2]
CMAKE = ROOT / 'firmware/.build-cache/idf-tools/tools/cmake/4.0.3/CMake.app/Contents/bin/cmake'
NINJA = ROOT / 'firmware/.build-cache/idf-tools/tools/ninja/1.12.1/ninja'


class NinjaPreflightTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='loom-ninja-preflight-')
        self.addCleanup(self.temporary.cleanup)
        self.source = Path(self.temporary.name).resolve()
        self.build = self.source / 'build'
        (self.source / 'items').mkdir()
        (self.source / 'items/a.txt').write_text('fixture\n')
        (self.source / 'CMakeLists.txt').write_text('''cmake_minimum_required(VERSION 3.20)
project(GlobPreflight NONE)
file(APPEND "${CMAKE_BINARY_DIR}/configuration-count.txt" "configured\\n")
file(GLOB items CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/items/*.txt")
add_custom_target(proof COMMAND "${CMAKE_COMMAND}" -E echo FIXTURE_PROOF_ONLY)
''')
        self.run_command([str(CMAKE), '-S', str(self.source), '-B', str(self.build),
                          '-G', 'Ninja', '-DCMAKE_MAKE_PROGRAM=' + str(NINJA)])
        self.pins = self.current_pins()
        self.dry_text = self.run_command([str(NINJA), '-n', '-d', 'explain',
                                          '-C', str(self.build), 'proof'])

    def run_command(self, argv):
        result = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout)
        return result.stdout

    def current_pins(self):
        return {n: gate.digest(self.build / n) for n in (
            'build.ninja', 'CMakeFiles/rules.ninja', 'CMakeFiles/VerifyGlobs.cmake',
            'CMakeFiles/cmake.verify_globs')}

    def inspect(self):
        return gate.inspect(self.build, CMAKE, self.pins)

    def verify(self):
        return gate.verify(self.build, CMAKE, self.pins, self.dry_text)

    def edit_generated(self, name, before, after):
        path = self.build / name
        text = path.read_text()
        self.assertEqual(text.count(before), 1)
        path.write_text(text.replace(before, after))
        self.pins = self.current_pins()

    def test_real_generated_shape(self):
        report = self.inspect()
        self.assertEqual(len(report['groups']), 1)
        self.assertIn(str(self.source / 'CMakeLists.txt'), report['inputs'])

    def test_exact_dry_explanation(self):
        gate.explain(self.inspect(), self.dry_text)
        self.assertIn('Re-running CMake...', self.dry_text)

    def test_real_read_only_glob_check(self):
        before = gate.state([str(self.build / p) for p in self.pins])
        report = self.verify()
        self.assertEqual(report['changes'], 0)
        self.assertFalse(report['deployment_ready'])
        self.assertEqual(before, gate.state(list(before)))

    def test_real_normal_ninja_prunes_reconfigure(self):
        count = self.build / 'configuration-count.txt'
        before = count.read_bytes()
        output = self.run_command([str(NINJA), '-C', str(self.build), 'proof'])
        self.assertIn('Re-checking globbed directories', output)
        self.assertIn('FIXTURE_PROOF_ONLY', output)
        self.assertNotIn('Re-running CMake', output)
        self.assertEqual(count.read_bytes(), before)

    def test_added_glob_rejected_without_stamp_change(self):
        stamp = self.build / 'CMakeFiles/cmake.verify_globs'
        before = stamp.stat().st_mtime_ns
        (self.source / 'items/b.txt').write_text('new\n')
        with self.assertRaises(gate.PreflightError):
            self.verify()
        self.assertEqual(stamp.stat().st_mtime_ns, before)

    def test_real_added_glob_requires_reconfigure(self):
        (self.source / 'items/b.txt').write_text('new\n')
        output = self.run_command([str(NINJA), '-C', str(self.build), 'proof'])
        self.assertIn('Re-running CMake', output)
        self.assertEqual((self.build / 'configuration-count.txt').read_text().count('configured'), 2)

    def test_removed_glob_rejected(self):
        (self.source / 'items/a.txt').unlink()
        with self.assertRaises(gate.PreflightError):
            self.verify()

    def test_newer_configuration_input_rejected(self):
        # Timestamp mutation is confined to this disposable fixture, never 274.
        path = self.source / 'CMakeLists.txt'
        newer = (self.build / 'build.ninja').stat().st_mtime_ns + 2_000_000_000
        os.utime(path, ns=(newer, newer))
        with self.assertRaisesRegex(gate.PreflightError, 'newer'):
            self.inspect()

    def test_real_newer_input_requires_reconfigure(self):
        path = self.source / 'CMakeLists.txt'
        path.write_text(path.read_text() + '# fixture change\n')
        output = self.run_command([str(NINJA), '-C', str(self.build), 'proof'])
        self.assertIn('Re-running CMake', output)
        self.assertEqual((self.build / 'configuration-count.txt').read_text().count('configured'), 2)

    def test_missing_regeneration_output_rejected(self):
        (self.build / 'cmake_install.cmake').unlink()
        with self.assertRaisesRegex(gate.PreflightError, 'output'):
            self.inspect()

    def test_missing_configuration_input_rejected(self):
        (self.source / 'CMakeLists.txt').unlink()
        with self.assertRaisesRegex(gate.PreflightError, 'input'):
            self.inspect()

    def test_symlink_input_rejected(self):
        path = self.source / 'CMakeLists.txt'
        replacement = self.source / 'linked-input.txt'
        replacement.write_bytes(path.read_bytes())
        path.unlink()
        path.symlink_to(replacement)
        with self.assertRaises(gate.PreflightError):
            self.inspect()

    def test_incomplete_pins_rejected(self):
        self.pins.pop('CMakeFiles/cmake.verify_globs')
        with self.assertRaisesRegex(gate.PreflightError, 'incomplete'):
            self.inspect()

    def test_wrong_generated_hash_rejected(self):
        self.pins['build.ninja'] = '0' * 64
        with self.assertRaisesRegex(gate.PreflightError, 'changed'):
            self.inspect()

    def test_unknown_regeneration_command_rejected(self):
        self.edit_generated('CMakeFiles/rules.ninja', '--regenerate-during-build',
                            '--trace --regenerate-during-build')
        with self.assertRaisesRegex(gate.PreflightError, 'regeneration command'):
            self.inspect()

    def test_duplicate_rule_rejected(self):
        path = self.build / 'CMakeFiles/rules.ninja'
        path.write_text(path.read_text() + '\nrule RERUN_CMAKE\n  command = unexpected\n')
        self.pins = self.current_pins()
        with self.assertRaisesRegex(gate.PreflightError, 'duplicate rule'):
            self.inspect()

    def test_missing_restat_rejected(self):
        self.edit_generated('build.ninja', '  pool = console\n  restat = 1\n', '  pool = console\n')
        with self.assertRaisesRegex(gate.PreflightError, 'restat'):
            self.inspect()

    def test_force_node_materialized_rejected(self):
        (self.build / 'CMakeFiles/VerifyGlobs.cmake_force').write_text('unexpected')
        with self.assertRaisesRegex(gate.PreflightError, 'forced node'):
            self.inspect()

    def test_additional_explanation_rejected(self):
        with self.assertRaisesRegex(gate.PreflightError, 'dry-run cause'):
            gate.explain(self.inspect(), self.dry_text + 'ninja explain: unrelated dirty input\n')

    def test_changed_explanation_rejected(self):
        with self.assertRaises(gate.PreflightError):
            gate.explain(self.inspect(), self.dry_text.replace('of phony edge', 'of unknown edge'))

    def test_unknown_script_command_rejected_before_execution(self):
        path = self.build / 'CMakeFiles/VerifyGlobs.cmake'
        path.write_text(path.read_text() + '\nfile(WRITE "' + str(self.source / 'bad') + '" "bad")\n')
        self.pins = self.current_pins()
        with self.assertRaisesRegex(gate.PreflightError, 'comparator'):
            self.verify()
        self.assertFalse((self.source / 'bad').exists())

    def test_outside_glob_rejected(self):
        self.edit_generated('CMakeFiles/VerifyGlobs.cmake', str(self.source / 'items/*.txt'), '/outside/*.txt')
        with self.assertRaisesRegex(gate.PreflightError, 'outside'):
            self.verify()

    def test_concurrent_metadata_change_rejected(self):
        def mutate(*args, **kwargs):
            path = self.source / 'CMakeLists.txt'
            path.write_text(path.read_text() + '# concurrent fixture change\n')
            return subprocess.CompletedProcess(args[0], 0, '', '')
        with mock.patch.object(gate.subprocess, 'run', side_effect=mutate):
            with self.assertRaisesRegex(gate.PreflightError, 'metadata changed'):
                self.verify()

    def test_comparator_uses_os_no_write_no_network(self):
        with mock.patch.object(gate.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, '', '')) as run:
            self.verify()
        argv = run.call_args.args[0]
        self.assertEqual(argv[:2], ['/usr/bin/sandbox-exec', '-p'])
        self.assertIn('(deny file-write*)', argv[2])
        self.assertIn('(deny network*)', argv[2])
        self.assertNotIn('--regenerate-during-build', argv)


if __name__ == '__main__':
    unittest.main(verbosity=2)
