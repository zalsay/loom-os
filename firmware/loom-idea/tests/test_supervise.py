"""Real ordinary local processes only; no SDK build, network or device I/O."""
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1]/'tools'
sys.path.insert(0, str(TOOLS))
import supervise
import native_build_v2

SLEEP = 'import time; time.sleep(20)'
RESIST = ('import signal,time,os; signal.signal(signal.SIGTERM,signal.SIG_IGN); '
          'print("READY",os.getpid(),flush=True); time.sleep(20)')


class SupervisionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='loom-idea-supervision-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.log, self.receipt = self.root/'task.log', self.root/'result.json'

    def run_task(self, body, **changes):
        args = dict(cwd=self.root, log_path=self.log, receipt_path=self.receipt,
            timeout=1, recording_deadline=time.monotonic()+10,
            term_grace=.2, kill_grace=.5, reserve=.2)
        args.update(changes)
        result = supervise.run([sys.executable, '-B', '-c', body], **args)
        print('PROCESS_RECEIPT '+self.id()+' '+json.dumps(result), flush=True)
        self.assertEqual(result, json.loads(self.receipt.read_text()))
        if result['log_sha256']:
            self.assertEqual(result['log_sha256'], hashlib.sha256(self.log.read_bytes()).hexdigest())
        if result['spawned'] and result['cleanup_complete']:
            self.assertFalse(supervise._group_exists(result['pgid']))
        return result

    def test_success_receipt_and_log(self):
        result = self.run_task('print("ACTUAL_EXIT_OK")')
        self.assertEqual((result['status'], result['child_exit']), ('succeeded', 0))
        self.assertEqual(result['cleanup_signals'], [])
        self.assertIn('ACTUAL_EXIT_OK', self.log.read_text())
        self.assertTrue(result['finished_before_recording_tail'])
        self.assertEqual(self.receipt.stat().st_mode & 0o777, 0o600)

    def test_nonzero_is_not_success(self):
        result = self.run_task('raise SystemExit(7)')
        self.assertEqual((result['status'], result['child_exit']), ('failed', 7))

    def test_timeout_graceful_term(self):
        result = self.run_task(SLEEP, timeout=.25)
        self.assertEqual(result['status'], 'timed_out')
        self.assertEqual(result['child_exit'], -signal.SIGTERM)
        self.assertEqual(result['cleanup_signals'], ['SIGTERM'])

    def test_timeout_resistant_child_killed(self):
        result = self.run_task(RESIST, timeout=.3)
        self.assertEqual(result['status'], 'timed_out')
        self.assertEqual(result['child_exit'], -signal.SIGKILL)
        self.assertEqual(result['cleanup_signals'], ['SIGTERM', 'SIGKILL'])
        self.assertTrue(result['cleanup_complete'])
        self.assertIn('READY', self.log.read_text())

    def test_resistant_child_and_grandchild(self):
        body = ('import subprocess,sys,signal,time,os\n'
            'signal.signal(signal.SIGTERM,signal.SIG_IGN)\n'
            'child=' + repr(RESIST) + '\n'
            'subprocess.Popen([sys.executable,"-B","-c",child])\n'
            'print("PARENT",os.getpid(),flush=True)\n'
            'time.sleep(20)\n')
        result = self.run_task(body, timeout=.4)
        self.assertTrue(result['cleanup_complete'])
        self.assertEqual(result['status'], 'timed_out')
        self.assertIn('READY', self.log.read_text())

    def test_parent_exit_cleans_lingering_child(self):
        body = 'import subprocess,sys; subprocess.Popen([sys.executable,"-B","-c",' + repr(SLEEP) + '])'
        result = self.run_task(body)
        self.assertEqual(result['child_exit'], 0)
        self.assertEqual(result['reason'], 'descendants_after_exit')
        self.assertNotEqual(result['status'], 'succeeded')
        self.assertTrue(result['cleanup_complete'])

    def test_external_group_not_signalled(self):
        outsider = subprocess.Popen([sys.executable, '-B', '-c', SLEEP], start_new_session=True)
        try:
            result = self.run_task(RESIST, timeout=.3)
            self.assertTrue(result['cleanup_complete'])
            self.assertIsNone(outsider.poll())
        finally:
            outsider.terminate()
            outsider.wait(timeout=3)

    def test_insufficient_budget_never_spawns(self):
        with mock.patch.object(supervise.subprocess, 'Popen') as spawn:
            result = self.run_task('raise Exception("MUST_NOT_RUN")', recording_deadline=time.monotonic()+.3)
        spawn.assert_not_called()
        self.assertEqual(result['status'], 'rejected')
        self.assertFalse(result['spawned'])
        self.assertIsNone(result['child_exit'])

    def test_budget_reserves_both_cleanup_stages(self):
        result = self.run_task('pass', recording_deadline=time.monotonic()+1.5)
        self.assertEqual(result['reason'], 'insufficient_recording_budget')
        self.assertFalse(result['spawned'])

    def test_existing_receipt_untouched(self):
        self.receipt.write_text('SEALED')
        with mock.patch.object(supervise.subprocess, 'Popen') as spawn:
            with self.assertRaises(FileExistsError):
                self.run_task('pass')
        spawn.assert_not_called()
        self.assertEqual(self.receipt.read_text(), 'SEALED')
        self.assertFalse(self.log.exists())

    def test_existing_log_refused_with_setup_receipt(self):
        self.log.write_text('SEALED_LOG')
        with mock.patch.object(supervise.subprocess, 'Popen') as spawn:
            result = self.run_task('pass')
        spawn.assert_not_called()
        self.assertFalse(result['spawned'])
        self.assertEqual(result['exception_class'], 'FileExistsError')
        self.assertNotEqual(result['status'], 'succeeded')
        self.assertEqual(self.log.read_text(), 'SEALED_LOG')

    def test_symlink_receipt_not_followed(self):
        target = self.root/'sealed'
        target.write_text('SEALED')
        self.receipt.symlink_to(target)
        with self.assertRaises(FileExistsError):
            self.run_task('pass')
        self.assertEqual(target.read_text(), 'SEALED')

    def test_invalid_numeric_inputs(self):
        for value in (float('nan'), float('inf'), True, 0, -1, '2'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.run_task('pass', timeout=value)
        self.assertFalse(self.receipt.exists())

    def test_invalid_argv(self):
        for command in ('echo hi', [], [''], ['x\0y']):
            with self.subTest(command=command), self.assertRaises(ValueError):
                supervise.run(command, cwd=self.root, log_path=self.log, receipt_path=self.receipt,
                    timeout=1, recording_deadline=time.monotonic()+10)

    def test_log_receipt_alias_refused(self):
        with self.assertRaises(ValueError):
            self.run_task('pass', log_path=self.receipt)
        self.assertFalse(self.receipt.exists())

    def test_missing_executable_has_receipt(self):
        result = supervise.run(['/nonexistent/loom-idea-fake-command'], cwd=self.root,
            log_path=self.log, receipt_path=self.receipt, timeout=.5,
            recording_deadline=time.monotonic()+30)
        print('PROCESS_RECEIPT '+self.id()+' '+json.dumps(result), flush=True)
        self.assertEqual(result['reason'], 'spawn_error')
        self.assertEqual(result['exception_class'], 'FileNotFoundError')
        self.assertFalse(result['spawned'])

    def test_missing_cwd_has_receipt(self):
        result = self.run_task('pass', cwd=self.root/'missing')
        self.assertFalse(result['spawned'])
        self.assertEqual(result['reason'], 'spawn_error')

    def test_signal_handlers_restored(self):
        old = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT)}
        self.run_task('pass')
        self.assertEqual(old, {s: signal.getsignal(s) for s in old})

    def test_non_main_thread_refused(self):
        errors = []
        def attempt():
            try:
                self.run_task('pass')
            except ValueError:
                errors.append(True)
        thread = threading.Thread(target=attempt)
        thread.start()
        thread.join(timeout=2)
        self.assertEqual(errors, [True])
        self.assertFalse(self.receipt.exists())

    def cancelled_cli(self, signum):
        command = [sys.executable, '-B', str(TOOLS/'supervise.py'), '--cwd', str(self.root),
            '--log', str(self.log), '--receipt', str(self.receipt), '--timeout', '8',
            '--recording-deadline', str(time.monotonic()+15), '--term-grace', '.2',
            '--kill-grace', '.5', '--reserve', '.2', '--', sys.executable, '-B', '-c', RESIST]
        with (self.root/'supervisor.log').open('w') as log:
            proc = subprocess.Popen(command, stdout=log, stderr=log)
            try:
                end = time.monotonic()+4
                while time.monotonic() < end and proc.poll() is None:
                    if self.log.exists() and 'READY' in self.log.read_text():
                        break
                    time.sleep(.01)
                else:
                    self.fail('fake task never became ready')
                proc.send_signal(signum)
                code = proc.wait(timeout=4)
                result = json.loads(self.receipt.read_text())
                print('CLI_RECEIPT '+self.id()+' '+json.dumps(result), flush=True)
                print('CLI_LOG '+(self.root/'supervisor.log').read_text(), flush=True)
                self.assertEqual(code, 128+signum)
                self.assertEqual(result['status'], 'cancelled')
                self.assertEqual(result['cancellation_signal'], signum)
                self.assertTrue(result['cleanup_complete'])
                self.assertFalse(supervise._group_exists(result['pgid']))
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=4)

    def test_outer_term_cleans_separate_child_group(self):
        self.cancelled_cli(signal.SIGTERM)

    def test_outer_int_cleans_separate_child_group(self):
        self.cancelled_cli(signal.SIGINT)

    def test_native_plan_isolated_and_build_only(self):
        folder = native_build_v2.ROOT/'copis/执行记录/2026-11-13-fake-plan'
        command, env, build = native_build_v2.plan(folder)
        self.assertIn('.deps/build-v2/2026-11-13-fake-plan', str(build))
        self.assertTrue(command[-1].endswith(' app partition-table'))
        self.assertNotIn('flash', command[-1])
        self.assertNotIn('recover', command[-1])
        self.assertIn('idf6.2_py3.12_env/bin', env['PATH'])
        self.assertFalse(folder.exists())

    @unittest.skipUnless(sys.platform == 'darwin', 'Darwin libproc only')
    def test_darwin_query_denied_is_not_absence(self):
        def denied(*args):
            supervise.ctypes.set_errno(1)
            return 0
        lib = mock.Mock()
        lib.proc_listpids.side_effect = denied
        with mock.patch.object(supervise.ctypes, 'CDLL', return_value=lib):
            with self.assertRaises(PermissionError):
                supervise._group_exists(12345)

    @unittest.skipUnless(sys.platform == 'darwin', 'Darwin libproc only')
    def test_darwin_query_empty_and_malformed(self):
        lib = mock.Mock()
        with mock.patch.object(supervise.ctypes, 'CDLL', return_value=lib):
            lib.proc_listpids.return_value = 0
            self.assertFalse(supervise._group_exists(12345))
            for size in (-1, 3, 65536):
                lib.proc_listpids.return_value = size
                with self.subTest(size=size), self.assertRaises(RuntimeError):
                    supervise._group_exists(12345)

    def test_group_query_failure_never_passes(self):
        with mock.patch.object(supervise, '_group_exists', side_effect=PermissionError(1, 'fixture')):
            result = self.run_task('pass')
        self.assertEqual(result['status'], 'cleanup_failed')
        self.assertFalse(result['cleanup_complete'])
        self.assertEqual(result['exception_class'], 'PermissionError')

    def test_native_plan_rejects_non_build_actions(self):
        folder = native_build_v2.ROOT/'copis/执行记录/fake'
        for action in ('flash', 'monitor', 'install', 'recover', 'app; echo BAD'):
            with self.subTest(action=action), self.assertRaises(ValueError):
                native_build_v2.plan(folder, action)

    def test_native_plan_rejects_outside_evidence(self):
        with self.assertRaises(ValueError):
            native_build_v2.plan(self.root)

    def test_native_execute_uses_same_process_supervisor(self):
        evidence = self.root/'执行记录'
        evidence.mkdir()
        output = evidence/'fake-build'
        deadline = time.monotonic()+20
        with mock.patch.object(native_build_v2, 'ROOT', self.root), \
                mock.patch.object(native_build_v2, 'PROJECT', self.root/'project'), \
                mock.patch.object(native_build_v2, 'run', return_value={'status': 'fake'}) as execute:
            result = native_build_v2.execute(output, recording_deadline=deadline, timeout=1)
            self.assertEqual(result, {'status': 'fake'})
            self.assertTrue(output.is_dir())
            args, kwargs = execute.call_args
            self.assertTrue(args[0][-1].endswith(' app partition-table'))
            self.assertEqual(kwargs['recording_deadline'], deadline)
            self.assertEqual(kwargs['receipt_path'], output/'process-receipt.json')
            self.assertEqual(kwargs['timeout'], 1)
            with self.assertRaises(FileExistsError):
                native_build_v2.execute(output, recording_deadline=deadline, timeout=1)
            self.assertEqual(execute.call_count, 1)

    def test_native_execute_refuses_existing_build(self):
        evidence = self.root/'执行记录'
        evidence.mkdir()
        output = evidence/'fake-build'
        project = self.root/'project'
        (project/'.deps/build-v2/fake-build').mkdir(parents=True)
        with mock.patch.object(native_build_v2, 'ROOT', self.root), \
                mock.patch.object(native_build_v2, 'PROJECT', project), \
                mock.patch.object(native_build_v2, 'run') as execute:
            with self.assertRaises(FileExistsError):
                native_build_v2.execute(output, recording_deadline=time.monotonic()+20)
            execute.assert_not_called()
        self.assertFalse(output.exists())


if __name__ == '__main__':
    unittest.main()
