"""Preserve 278's failed fixtures. All external commands use sibling sandboxes.

This Python coordinator must NOT itself be wrapped in sandbox-exec: macOS
rejects installing the comparator sandbox inside another sandbox. Fixture
configure/Ninja commands are network-blocked; the production comparator keeps
its original no-network/no-file-write sandbox. No firmware is configured.
"""
import os
import subprocess
from tools.tests import test_mosaico_ninja_preflight as original


class NinjaPreflightTests(original.NinjaPreflightTests):
    def run_command(self, argv):
        command=['/usr/bin/sandbox-exec','-p',
                 '(version 1)(allow default)(deny network*)',*argv]
        if not hasattr(self,'command_history'):self.command_history=[]
        self.command_history.append(command)
        result=subprocess.run(command,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                              text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stdout)
        return result.stdout

    def edit_comparator(self, text):
        # Only this test's disposable comparator. Never normalize real inputs.
        path=self.build/'CMakeFiles/VerifyGlobs.cmake'
        self.assertTrue(path.is_relative_to(self.source))
        before=path.stat()
        path.write_text(text)
        os.utime(path,ns=(before.st_atime_ns,before.st_mtime_ns))
        self.pins=self.current_pins()

    def test_missing_restat_rejected(self):
        # Other CMake-generated edges also have restat: bind the unique edge.
        prefix='build '+str(self.build/'CMakeFiles/cmake.verify_globs')+': VERIFY_GLOBS | '+str(self.build/'CMakeFiles/VerifyGlobs.cmake_force')+'\n'
        self.edit_generated('build.ninja',prefix+'  pool = console\n  restat = 1\n',prefix+'  pool = console\n')
        with self.assertRaisesRegex(original.gate.PreflightError,'restat'):self.inspect()

    def test_outside_glob_rejected(self):
        path=self.build/'CMakeFiles/VerifyGlobs.cmake'
        self.edit_comparator(path.read_text().replace(str(self.source/'items/*.txt'),'/outside/*.txt'))
        with self.assertRaisesRegex(original.gate.PreflightError,'outside'):self.verify()

    def test_unknown_script_command_rejected_before_execution(self):
        path=self.build/'CMakeFiles/VerifyGlobs.cmake'
        self.edit_comparator(path.read_text()+'\nfile(WRITE "'+str(self.source/'bad')+'" "bad")\n')
        with self.assertRaisesRegex(original.gate.PreflightError,'comparator'):self.verify()
        self.assertFalse((self.source/'bad').exists())

    def test_all_fixture_commands_use_network_sandbox(self):
        self.assertEqual(len(self.command_history),2)
        for command in self.command_history:
            self.assertEqual(command[:3],['/usr/bin/sandbox-exec','-p','(version 1)(allow default)(deny network*)'])
        self.assertIn(str(original.CMAKE),self.command_history[0])
        self.assertIn(str(original.NINJA),self.command_history[1])

    def test_comparator_negative_fixture_keeps_generated_mtime(self):
        path=self.build/'CMakeFiles/VerifyGlobs.cmake';before=path.stat().st_mtime_ns
        self.edit_comparator(path.read_text()+'\nexecute_process(COMMAND unexpected)\n')
        self.assertEqual(path.stat().st_mtime_ns,before)
        with self.assertRaisesRegex(original.gate.PreflightError,'comparator'):self.verify()
