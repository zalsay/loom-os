"""Real local subprocess and files, fake CDC/ROM only; no device access.

The fixture subprocess calls the production worker function. Popen's exact
production argv is asserted then replaced with this fixture entry, so this is
not proof of the production -m CLI or real serial compatibility.
"""
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools import mosaico_ram_launcher as m
from tools.tests.test_mosaico_ram_reader import Fake, Clock, REFERENCE, SHA, SITE

ARTIFACT = SITE / 'esptool/targets/stub_flasher/2/esp32s31.json'
REAL_POPEN = subprocess.Popen


def fixture_scope(root):
    stack = ExitStack()
    stack.enter_context(patch.object(m, 'PRIVATE', root / 'attempts'))
    stack.enter_context(patch.object(m, 'BASELINE', root / 'baseline'))
    stack.enter_context(patch.object(m, 'SESSIONS', root / 'sessions'))
    stack.enter_context(patch.object(m.core, 'BASELINE_299_SHA', SHA))
    ready = json.loads((root / 'sessions/pilot/formal-RECORDERS.READY.json').read_text())
    commands = {r['pid']: r['argv'] for r in ready['recorders']}
    def fake_identity(pid, argv):
        if commands.get(pid) != argv:
            raise m.IdentityUnavailable('fixture identity mismatch')
    stack.enter_context(patch.object(m, 'require_process_argv', side_effect=fake_identity))
    return stack


def fixture_worker(root, mode):
    # Production imports remain real, but hardware-facing constructors are fake.
    with fixture_scope(root), ExitStack() as stack:
        clock = Clock()
        wire = Fake(clock)
        events = []
        class Port:
            def __init__(self, **kwargs):
                assert kwargs['port'] is None and kwargs['exclusive']
                self.port = None
                self.timeout = self.write_timeout = 1
                self.is_open = False
                self.dtr = self.rts = None
                events.append('construct_closed')
            def open(self):
                assert not self.is_open and self.dtr is False and self.rts is False
                self.is_open = True
                events.append('open')
            def fileno(self): return -987654
            def close(self):
                self.is_open = False
                events.append('close')
        class ROM:
            IS_STUB = False
            def __init__(self, port, baud, trace_enabled):
                assert port.is_open and baud == 115200 and trace_enabled is False
                self._port = port
                events.append('loader')
            def command(self, op=None, payload=None, checksum=0, timeout=None):
                if op is None: return wire.response(timeout)
                return wire.command(op, payload, checksum, timeout)
            def read(self): return wire.read(self._port.timeout)
            def write(self, payload): return wire.write(payload, self._port.write_timeout)
        def inventory(*, owner_pid=None):
            assert owner_pid in (None, os.getpid())
            events.append('inventory_owned' if owner_pid else 'inventory_free')
            name = '/dev/cu.usbmodem_FAKE'
            return m.core.Inventory(time.monotonic(), (m.core.Port(name, 0x303a, 0x20, False),)), (name, 0x303a, 0x20, 'fixture', 'fixture', 41, 42)
        real_fstat = os.fstat
        stack.enter_context(patch('serial.Serial', Port))
        stack.enter_context(patch('serial.serial_for_url', side_effect=AssertionError('unexpected real serial')))
        stack.enter_context(patch('esptool.targets.esp32s31.ESP32S31ROM', ROM))
        stack.enter_context(patch.object(m, 'inventory', side_effect=inventory))
        stack.enter_context(patch.object(m.os, 'fstat', side_effect=lambda fd: SimpleNamespace(st_rdev=41, st_ino=42) if fd == -987654 else real_fstat(fd)))
        if mode == 'read_failure': wire.frames[3] = TimeoutError('PRIVATE_ERROR_SENTINEL')
        if mode == 'hang':
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            time.sleep(20)
            return 9
        if mode == 'empty_success': return 0
        attempt = root / 'attempts/pilot'
        code = 0
        try:
            m.worker(attempt)
            if mode == 'corrupt_output':
                (attempt / 'reads/pass2.bin').write_bytes(b'Z' * 4096)
            elif mode == 'duplicate_worker':
                before = len(wire.calls)
                try: m.worker(attempt)
                except FileExistsError: events.append('duplicate_rejected')
                else: raise AssertionError('second worker accepted')
                assert len(wire.calls) == before
        except BaseException:
            code = 2
        finally:
            evidence = dict(pid=os.getpid(), events=events,
                ops=[c[0] for c in wire.calls], acks=[b.hex() for b in wire.acks])
            fd = os.open(root / 'fixture-evidence.json', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'w') as f: json.dump(evidence, f)
        return code


class WorkerIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.root.chmod(0o700)
        for name in ('baseline', 'attempts', 'sessions'):
            (self.root / name).mkdir(mode=0o700)
        for name in ('pass1.bin', 'pass2.bin'):
            p = self.root / 'baseline' / name
            p.write_bytes(REFERENCE); p.chmod(0o600)
        self.session = self.root / 'sessions/pilot'; self.session.mkdir()
        self.attempt = self.root / 'attempts/pilot'
        records = [dict(role=role, pid=9001+i, started_at=m.datetime.now(m.timezone.utc).isoformat(),
            argv=['/usr/sbin/screencapture','-x','-l',str(625+i),'-v','-V','120',str(self.session/'formal'/(role+'.mov'))])
            for i, role in enumerate(('Otty','MAC-camera-preview'))]
        raw = json.dumps(dict(method='live system timer events', seconds=120, recorders=records)).encode()
        (self.session / 'formal-RECORDERS.READY.json').write_bytes(raw)
        self.ready_sha = hashlib.sha256(raw).hexdigest()
        self.children = []
        def reap():
            for p in self.children:
                if p.poll() is None: os.killpg(p.pid, signal.SIGKILL); p.wait(timeout=2)
        self.addCleanup(reap)

    def run_case(self, mode, *, short_timeout=False):
        def launch(argv, **kwargs):
            self.assertEqual(argv, [sys.executable,'-B','-m','tools.mosaico_ram_launcher','--worker',str(self.attempt)])
            self.assertTrue(kwargs['start_new_session'])
            self.assertEqual(kwargs['stdout'], subprocess.DEVNULL)
            p = REAL_POPEN([sys.executable, '-B', str(Path(__file__).resolve()), '--fixture-worker', str(self.root), mode], **kwargs)
            self.children.append(p)
            return p
        supervise = m.supervise_process
        with fixture_scope(self.root), ExitStack() as stack:
            stack.enter_context(patch.object(m.subprocess, 'Popen', side_effect=launch))
            if short_timeout:
                stack.enter_context(patch.object(m, 'supervise_process', side_effect=lambda p: supervise(p, seconds=.3)))
            return m.execute(self.session, self.ready_sha, ARTIFACT, ack=m.ACK, approved_at=time.time())

    def test_complete_child_worker_readback_and_parent_acceptance(self):
        report = self.run_case('success')
        self.assertEqual(report['status'], 'fixed_RAM_pilot_verified_against_session299')
        self.assertFalse(report['deployment_ready'])
        evidence = json.loads((self.root/'fixture-evidence.json').read_text())
        self.assertNotEqual(evidence['pid'], os.getpid())
        self.assertEqual(evidence['events'].count('open'), 1)
        self.assertEqual(evidence['events'].count('close'), 1)
        self.assertEqual(evidence['ops'][-2:], [0xd2, 0xd2])
        self.assertEqual(evidence['acks'], ['00100000','00100000'])
        self.assertTrue(set(evidence['ops']) <= {8,0x14,0xd,0xa,9,5,7,6,0xd2})
        for name in ('pass1.bin', 'pass2.bin'):
            self.assertEqual(m.private_read(self.attempt/'reads'/name,4096), REFERENCE)
        for name in ('request','consumed','opening','acquired','worker-result','supervisor-result'):
            self.assertIsInstance(json.loads(m.private_read(self.attempt/(name+'.json'),32768)),dict)
        with self.assertRaises(FileExistsError): self.run_case('success')
        self.assertEqual(len(self.children),1)

    def test_worker_failure_retains_partial_and_sanitized_error(self):
        report = self.run_case('read_failure')
        self.assertEqual(report['status'],'failed_unknown_device_state_no_retry')
        self.assertEqual(report['returncode'],2)
        self.assertEqual(m.private_read(self.attempt/'reads/pass1.bin',4096),REFERENCE)
        self.assertFalse((self.attempt/'worker-result.json').exists())
        body = (self.attempt/'worker-failure.json').read_text()
        self.assertIn('TimeoutError',body); self.assertNotIn('PRIVATE_ERROR_SENTINEL',body)
        self.assertEqual(json.loads((self.root/'fixture-evidence.json').read_text())['events'].count('close'),1)

    def test_zero_child_exit_without_receipt_rejected(self):
        with self.assertRaises(FileNotFoundError): self.run_case('empty_success')
        self.assertTrue((self.attempt/'supervisor-failure.json').is_file())

    def test_modified_child_readback_rejected_by_parent(self):
        with self.assertRaises(m.core.Rejected): self.run_case('corrupt_output')
        self.assertTrue((self.attempt/'worker-result.json').is_file())
        self.assertFalse((self.attempt/'supervisor-result.json').exists())

    def test_second_worker_consumption_rejected_without_more_commands(self):
        self.assertEqual(self.run_case('duplicate_worker')['returncode'],0)
        self.assertIn('duplicate_rejected',json.loads((self.root/'fixture-evidence.json').read_text())['events'])

    def test_hung_child_terminated_and_reaped_without_retry(self):
        report = self.run_case('hang',short_timeout=True)
        self.assertTrue(report['timed_out'])
        self.assertIsNotNone(self.children[0].poll())
        self.assertEqual(len(self.children),1)
        self.assertFalse((self.attempt/'worker-result.json').exists())


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == '--fixture-worker':
        raise SystemExit(fixture_worker(Path(sys.argv[2]),sys.argv[3]))
    unittest.main()
