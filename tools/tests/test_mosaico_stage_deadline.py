"""Real ordinary process groups, no hardware; run inside offline OS sandbox."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest

from tools import mosaico_stage_deadline as m


class StageDeadlineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='loom-deadline-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def stages(self, block=None, fail=None):
        result = {}
        for name in m.PHASES:
            def phase(name=name):
                with (self.root/'events').open('a') as f:
                    f.write(name+'\n')
                if name == fail:
                    raise RuntimeError('PRIVATE_ERROR_SENTINEL')
                if name == block:
                    signal.signal(signal.SIGTERM, signal.SIG_IGN)
                    time.sleep(20)
            result[name] = phase
        return result

    def assert_blocked(self, phase):
        result = m.run_stages(self.stages(block=phase), seconds=.2, grace=.02)
        self.assertTrue(result['timed_out'])
        self.assertEqual(result['status'], 'failed_no_retry')
        self.assertLess(result['elapsed_seconds'], 2)
        self.assertEqual(result['phases'], list(m.PHASES[:m.PHASES.index(phase)+1]))
        self.assertEqual((self.root/'events').read_text().splitlines(), result['phases'])
        with self.assertRaises(ChildProcessError):
            os.waitpid(result['pid'], os.WNOHANG)

    def test_success_runs_all_stages_once(self):
        result = m.run_stages(self.stages(), seconds=2, grace=0)
        self.assertEqual(result['status'], 'stages_verified')
        self.assertEqual(result['phases'], list(m.PHASES))
        self.assertFalse(result['deployment_ready'])

    def test_prepare_hang_is_bounded(self): self.assert_blocked('prepare')
    def test_launch_hang_is_bounded(self): self.assert_blocked('launch')
    def test_worker_hang_is_bounded(self): self.assert_blocked('work')
    def test_parent_acceptance_hang_is_bounded(self): self.assert_blocked('verify')

    def test_failure_keeps_partial_without_error_body_or_retry(self):
        result = m.run_stages(self.stages(fail='work'), seconds=2, grace=0)
        self.assertEqual(result['returncode'], 2)
        self.assertNotIn('PRIVATE_ERROR_SENTINEL', repr(result))
        self.assertEqual((self.root/'events').read_text().splitlines(), ['prepare','launch','work'])

    def test_bare_zero_exit_rejected(self):
        stages = self.stages()
        stages['verify'] = lambda: os._exit(0)
        result = m.run_stages(stages, seconds=2, grace=0)
        self.assertEqual(result['returncode'], 0)
        self.assertEqual(result['status'], 'failed_no_retry')

    def test_inherited_worker_is_killed_when_leader_times_out(self):
        heartbeat = self.root/'heartbeat'
        script = "import pathlib,time,signal; signal.signal(signal.SIGTERM,signal.SIG_IGN); p=pathlib.Path("+repr(str(heartbeat))+");\nwhile True: p.write_text(str(time.monotonic())); time.sleep(.01)"
        stages = self.stages()
        def work():
            subprocess.Popen([sys.executable,'-B','-c',script], start_new_session=False)
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            time.sleep(20)
        stages['work'] = work
        result = m.run_stages(stages, seconds=.5, grace=.02)
        self.assertTrue(result['timed_out'])
        self.assertTrue(heartbeat.is_file())
        before = heartbeat.read_bytes()
        time.sleep(.1)
        self.assertEqual(heartbeat.read_bytes(), before)

    def test_invalid_budget_rejected_before_callbacks(self):
        for budget in (0, -1, float('nan'), float('inf'), True, 61):
            with self.assertRaises(ValueError):
                m.run_stages(self.stages(), seconds=budget)
        self.assertFalse((self.root/'events').exists())

    def test_wrong_stage_order_rejected(self):
        with self.assertRaises(ValueError):
            m.run_stages(dict(reversed(list(self.stages().items()))), seconds=1)


if __name__ == '__main__':
    unittest.main()
