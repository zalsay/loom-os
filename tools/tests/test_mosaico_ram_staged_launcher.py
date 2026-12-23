"""Production stage adapter + local processes; fake CDC and public fixture.

Exact production worker argv is asserted, then substituted with our fixture
entry. This does not validate a successful production -m exec or real serial.
"""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools import mosaico_ram_staged_launcher as m
from tools.tests import test_mosaico_ram_launcher_integration as integration
from tools.tests.test_mosaico_ram_launcher_integration import (
    ARTIFACT, REAL_POPEN, fixture_scope, fixture_worker)


def adapter_worker(root, mode):
    code = fixture_worker(root, 'success' if mode in ('tamper', 'descendant', 'heartbeat_hang') else mode)
    if mode == 'tamper':
        p = root/'attempts/pilot/worker-result.json'
        result = json.loads(p.read_text())
        result['reference_is_session299'] = 'true'
        p.write_text(json.dumps(result))
    if mode in ('descendant', 'heartbeat_hang'):
        heartbeat = root/'heartbeat'
        script = ("import pathlib,time,signal;signal.signal(signal.SIGTERM,signal.SIG_IGN);"
                  "p=pathlib.Path("+repr(str(heartbeat))+");\n"
                  "while True:p.write_text(str(time.monotonic()));time.sleep(.01)")
        REAL_POPEN([sys.executable, '-B', '-c', script], start_new_session=False,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)
        until = time.monotonic()+1
        while not heartbeat.exists() and time.monotonic()<until:
            time.sleep(.005)
        assert heartbeat.exists()
        if mode == 'heartbeat_hang':
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            time.sleep(20)
    return code


class StagedLauncherTests(unittest.TestCase):
    def setUp(self):
        # Reuse file fixtures only, not the legacy detached-worker runner.
        integration.WorkerIntegrationTests.setUp(self)

    def run_case(self, mode='success', *, seconds=4, hang=None, fail=None, cancel=None):
        legacy = m.legacy
        def launch(argv, **kwargs):
            self.assertEqual(argv, [sys.executable, '-B', '-m',
                'tools.mosaico_ram_launcher', '--worker', str(self.attempt)])
            self.assertIs(kwargs['start_new_session'], False)
            self.assertTrue(kwargs['close_fds'])
            self.assertEqual(kwargs['cwd'], ROOT)
            self.assertEqual(kwargs['env'], {'PATH':'/usr/bin:/bin:/usr/sbin:/sbin',
                'PYTHONDONTWRITEBYTECODE':'1'})
            for key in ('stdin','stdout','stderr'):
                self.assertEqual(kwargs[key],subprocess.DEVNULL)
            if hang == 'launch':
                signal.signal(signal.SIGTERM, signal.SIG_IGN)
                time.sleep(20)
            p = REAL_POPEN([sys.executable, '-B', str(Path(__file__).resolve()),
                '--fixture-worker', str(self.root), mode], **kwargs)
            (self.root/'group.json').write_text(json.dumps({
                'leader':os.getpid(), 'group':os.getpgrp(),
                'worker_group':os.getpgid(p.pid)}))
            return p
        original_baseline, original_read = legacy.baseline, legacy.private_read
        def baseline():
            if hang == 'prepare':
                signal.signal(signal.SIGTERM, signal.SIG_IGN)
                time.sleep(20)
            return original_baseline()
        def private_read(path, limit):
            if Path(path).name == 'worker-result.json':
                if hang == 'verify':
                    signal.signal(signal.SIGTERM, signal.SIG_IGN)
                    time.sleep(20)
                if fail == 'verify':
                    raise KeyboardInterrupt('PRIVATE_ERROR_SENTINEL')
            return original_read(path, limit)
        original_select = m.deadline.select.select
        def select(*args):
            if cancel is not None and (self.root/'heartbeat').exists():
                raise cancel('PRIVATE_ERROR_SENTINEL')
            return original_select(*args)
        with fixture_scope(self.root), patch.object(m.subprocess, 'Popen', side_effect=launch), \
                patch.object(legacy, 'baseline', side_effect=baseline), \
                patch.object(legacy, 'private_read', side_effect=private_read), \
                patch.object(m.deadline.select, 'select', side_effect=select):
            return m.execute(self.session, self.ready_sha, ARTIFACT,
                ack=legacy.ACK, approved_at=time.time()-86400, seconds=seconds)

    def assert_failed(self, report):
        self.assertEqual(report['status'],'failed_unknown_device_state_no_retry')
        self.assertFalse(report['deployment_ready'])
        with self.assertRaises(ChildProcessError):
            os.waitpid(report['pid'],os.WNOHANG)

    def test_success_inherits_group_and_claims_once(self):
        report = self.run_case()
        self.assertEqual(report['status'],'fixed_RAM_pilot_verified_against_session299')
        self.assertEqual(report['phases'],list(m.deadline.PHASES))
        g = json.loads((self.root/'group.json').read_text())
        self.assertEqual(g['leader'],g['group'])
        self.assertEqual(g['worker_group'],g['group'])
        self.assert_failed(self.run_case())
        self.assertTrue((self.attempt/'consumed.json').exists())

    def test_missing_approval_rejected_before_attempt_or_launch(self):
        with fixture_scope(self.root):
            report=m.execute(self.session,self.ready_sha,ARTIFACT)
        self.assert_failed(report)
        self.assertFalse(self.attempt.exists())
        self.assertEqual(report['phases'],['prepare'])

    def test_changed_recording_rejected_before_attempt(self):
        self.ready_sha='0'*64
        self.assert_failed(self.run_case())
        self.assertFalse(self.attempt.exists())

    def test_changed_baseline_rejected_before_attempt(self):
        (self.root/'baseline/pass2.bin').write_bytes(b'Z'*4096)
        self.assert_failed(self.run_case())
        self.assertFalse(self.attempt.exists())

    def test_prepare_hang_within_outer_deadline(self):
        report=self.run_case(hang='prepare',seconds=.25)
        self.assert_failed(report);self.assertTrue(report['timed_out'])
        self.assertEqual(report['phases'],['prepare'])
        self.assertFalse(self.attempt.exists())

    def test_popen_call_hang_within_outer_deadline(self):
        report=self.run_case(hang='launch',seconds=.25)
        self.assert_failed(report);self.assertTrue(report['timed_out'])
        self.assertEqual(report['phases'],['prepare','launch'])
        self.assertTrue((self.attempt/'launching.json').exists())
        self.assertFalse((self.attempt/'consumed.json').exists())

    def test_worker_hang_killed_with_leader(self):
        report=self.run_case('hang',seconds=.8)
        self.assert_failed(report);self.assertTrue(report['timed_out'])
        self.assertLess(report['elapsed_seconds'],3)
        self.assertEqual(report['phases'],['prepare','launch','work'])

    def test_verify_hang_keeps_worker_readback(self):
        report=self.run_case(hang='verify',seconds=1)
        self.assert_failed(report);self.assertTrue(report['timed_out'])
        self.assertEqual(report['phases'],list(m.deadline.PHASES))
        self.assertTrue((self.attempt/'worker-result.json').exists())
        self.assertFalse((self.attempt/'supervisor-result.json').exists())

    def test_tampered_receipt_rejected(self):
        self.assert_failed(self.run_case('tamper'))
        self.assertTrue((self.attempt/'supervisor-failure.json').exists())

    def test_zero_exit_without_receipt_rejected(self):
        self.assert_failed(self.run_case('empty_success'))
        self.assertFalse((self.attempt/'supervisor-result.json').exists())

    def test_changed_readback_rejected(self):
        self.assert_failed(self.run_case('corrupt_output'))

    def test_worker_failure_retains_partial(self):
        self.assert_failed(self.run_case('read_failure'))
        self.assertEqual((self.attempt/'reads/pass1.bin').stat().st_size,4096)
        self.assertNotIn('PRIVATE_ERROR_SENTINEL',
                         (self.attempt/'worker-failure.json').read_text())

    def test_acceptance_interrupt_sanitized_and_cleaned(self):
        report=self.run_case(fail='verify')
        self.assert_failed(report)
        body=(self.attempt/'supervisor-failure.json').read_text()
        self.assertIn('KeyboardInterrupt',body)
        self.assertNotIn('PRIVATE_ERROR_SENTINEL',body)

    def test_descendant_removed_after_normal_leader_exit(self):
        report=self.run_case('descendant')
        self.assertEqual(report['status'],'fixed_RAM_pilot_verified_against_session299')
        before=(self.root/'heartbeat').read_bytes()
        time.sleep(.1)
        self.assertEqual((self.root/'heartbeat').read_bytes(),before)

    def assert_parent_cancellation(self, exception):
        with self.assertRaises(exception):
            self.run_case('heartbeat_hang',cancel=exception)
        before=(self.root/'heartbeat').read_bytes()
        time.sleep(.1)
        self.assertEqual((self.root/'heartbeat').read_bytes(),before)
        self.assertTrue((self.attempt/'worker-result.json').exists())
        self.assertFalse((self.attempt/'supervisor-result.json').exists())

    def test_parent_interrupt_cleans_group(self):
        self.assert_parent_cancellation(KeyboardInterrupt)

    def test_parent_exception_cleans_group(self):
        self.assert_parent_cancellation(RuntimeError)

    def test_reject_background_thread_before_fork(self):
        errors=[]
        def call():
            try:m.execute(self.session,self.ready_sha,ARTIFACT)
            except m.legacy.core.Rejected as e:errors.append(str(e))
        t=threading.Thread(target=call);t.start();t.join(timeout=1)
        self.assertEqual(errors,['single-threaded main caller required'])
        self.assertFalse(self.attempt.exists())

    def test_reject_other_python_thread_before_fork(self):
        stop=threading.Event()
        t=threading.Thread(target=stop.wait);t.start()
        try:
            with self.assertRaises(m.legacy.core.Rejected):
                m.execute(self.session,self.ready_sha,ARTIFACT)
        finally:stop.set();t.join(timeout=1)
        self.assertFalse(self.attempt.exists())


if __name__ == '__main__':
    if len(sys.argv)==4 and sys.argv[1]=='--fixture-worker':
        raise SystemExit(adapter_worker(Path(sys.argv[2]),sys.argv[3]))
    unittest.main()
