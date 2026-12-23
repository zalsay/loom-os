import hashlib
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch, Mock

from tools import mosaico_ram_launcher as m


class PrivateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.root.chmod(0o700)
        self.addCleanup(self.tmp.cleanup)

    def put(self, name, data=b'fixture'):
        p = self.root / name
        p.write_bytes(data)
        p.chmod(0o600)
        return p

    def test_private_read(self):
        self.assertEqual(m.private_read(self.put('a'), 7), b'fixture')

    def test_private_mode_and_oversize_rejected(self):
        p = self.put('a')
        with self.assertRaises(m.core.Rejected): m.private_read(p, 3)
        p.chmod(0o644)
        with self.assertRaises(m.core.Rejected): m.private_read(p, 9)

    def test_symlink_and_hardlink_rejected(self):
        p = self.put('a')
        (self.root / 'link').symlink_to(p)
        with self.assertRaises(OSError): m.private_read(self.root / 'link', 20)
        os.link(p, self.root / 'hard')
        with self.assertRaises(m.core.Rejected): m.private_read(p, 20)

    def test_parent_mode_and_traversal_rejected(self):
        p = self.put('a')
        self.root.chmod(0o755)
        with self.assertRaises(m.core.Rejected): m.private_read(p, 20)
        self.root.chmod(0o700)
        (self.root / 'alias').symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(m.core.Rejected): m.private_read(self.root / 'alias/a', 20)

    def test_two_baselines_verified_fixture_only(self):
        raw = b'x' * 4096
        self.put('pass1.bin', raw); self.put('pass2.bin', raw)
        with patch.object(m, 'BASELINE', self.root), patch.object(m.core, 'BASELINE_299_SHA', hashlib.sha256(raw).hexdigest()):
            self.assertEqual(m.baseline(), raw)

    def test_baseline_mismatch_never_reads_device(self):
        self.put('pass1.bin', b'x' * 4096); self.put('pass2.bin', b'y' * 4096)
        with patch.object(m, 'BASELINE', self.root), patch.object(m, 'inventory') as probe:
            with self.assertRaises(m.core.Rejected): m.acquire_and_read(None, None, None, None, None)
            probe.assert_not_called()

    def test_baseline_digest_drift_rejected(self):
        self.put('pass1.bin', b'x' * 4096); self.put('pass2.bin', b'x' * 4096)
        with patch.object(m, 'BASELINE', self.root):
            with self.assertRaises(m.core.Rejected): m.baseline()

    def test_journal_modes_and_no_overwrite(self):
        j = m.Journal(self.root / 'attempt')
        self.addCleanup(j.close)
        j.save('event.json', {'state': 'unknown'})
        self.assertEqual(stat.S_IMODE((self.root / 'attempt/event.json').stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE((self.root / 'attempt').stat().st_mode), 0o700)
        with self.assertRaises(FileExistsError): j.save('event.json', {})
        with self.assertRaises(FileExistsError): m.Journal(self.root / 'attempt')

    def test_journal_invalid_name_and_size(self):
        j = m.Journal(self.root / 'attempt'); self.addCleanup(j.close)
        with self.assertRaises(m.core.Rejected): j.save('../escape.json', {})
        with self.assertRaises(m.core.Rejected): j.save('big.json', {'a': 'x' * 40000})

    def test_default_authorization_no_side_effect(self):
        with patch.object(m, 'recording_gate') as gate, patch.object(m, 'baseline') as base, patch.object(m.subprocess, 'Popen') as spawn:
            with self.assertRaises(m.core.Rejected): m.execute(None, None, None)
            gate.assert_not_called(); base.assert_not_called(); spawn.assert_not_called()

    def test_authorization_exact_and_finite(self):
        m.authorization(m.ACK, 100, now=101)
        for ack, t in ((None, 100), ('wrong', 100), (m.ACK, None), (m.ACK, '100'),
                (m.ACK, 0), (m.ACK, -1), (m.ACK, 200), (m.ACK, float('nan')),
                (m.ACK, float('inf')), (m.ACK, True)):
            with self.subTest(ack=ack, approved_at=t):
                with self.assertRaises(m.core.Rejected): m.authorization(ack, t, now=150)

    def test_authorization_does_not_expire_after_120_seconds(self):
        for age in (0, 120, 121, 129.486, 3600, 86400, 365 * 86400):
            with self.subTest(age=age):
                m.authorization(m.ACK, 100, now=100 + age)

    def test_invalid_clock_rejected(self):
        for now in (float('nan'), float('inf'), True, '150'):
            with self.subTest(now=now):
                with self.assertRaises(m.core.Rejected): m.authorization(m.ACK, 100, now=now)

    def test_worker_outside_private_no_io(self):
        with patch.object(m, 'acquire_and_read') as run:
            with self.assertRaises(m.core.Rejected): m.worker(self.root / 'elsewhere')
            run.assert_not_called()

    def test_worker_claim_is_single_use(self):
        folder = self.root / 'test303'; j=m.Journal(folder)
        j.save('request.json',dict(session=str(self.root/'test303'),ready_sha='fake',artifact_path='fake',ack=m.ACK,approved_at=time.time()-86400))
        j.close()
        with patch.object(m,'PRIVATE',self.root), patch.object(m,'acquire_and_read',return_value={'status':'fake_only'}) as run:
            m.worker(folder)
            with self.assertRaises(FileExistsError): m.worker(folder)
            run.assert_called_once()

    def test_worker_failure_body_not_logged(self):
        folder = self.root / 'test303'; j=m.Journal(folder)
        j.save('request.json',dict(session=str(self.root/'test303'),ready_sha='fake',artifact_path='fake',ack=m.ACK,approved_at=time.time()))
        j.close()
        with patch.object(m,'PRIVATE',self.root), patch.object(m,'acquire_and_read',side_effect=OSError('SECRET_BODY')):
            with self.assertRaises(OSError): m.worker(folder)
        body=(folder/'worker-failure.json').read_text()
        self.assertNotIn('SECRET_BODY',body); self.assertIn('OSError',body)

    def test_zero_exit_missing_receipt_not_success(self):
        session=self.root/'sessions/test303'
        with patch.object(m,'PRIVATE',self.root), patch.object(m,'recording_gate'), patch.object(m,'baseline'), patch.object(Path,'read_bytes',return_value=b'fake'), patch.object(m.core,'artifact'), patch.object(m.subprocess,'Popen') as spawn, patch.object(m,'supervise_process',return_value=dict(returncode=0,timed_out=False)):
            with self.assertRaises(FileNotFoundError): m.execute(session,'sha','artifact',ack=m.ACK,approved_at=time.time())
            self.assertTrue(spawn.call_args.kwargs['start_new_session'])
            self.assertEqual(spawn.call_args.kwargs['stdout'],subprocess.DEVNULL)
        self.assertTrue((self.root/'test303/supervisor-failure.json').is_file())

    def test_supervisor_timeout_recorded_without_retry(self):
        session=self.root/'sessions/test303'
        with patch.object(m,'PRIVATE',self.root), patch.object(m,'recording_gate'), patch.object(m,'baseline'), patch.object(Path,'read_bytes',return_value=b'fake'), patch.object(m.core,'artifact'), patch.object(m.subprocess,'Popen') as spawn, patch.object(m,'supervise_process',return_value=dict(returncode=-9,timed_out=True)):
            r=m.execute(session,'sha','artifact',ack=m.ACK,approved_at=time.time())
            self.assertEqual(r['status'],'failed_unknown_device_state_no_retry'); spawn.assert_called_once()
            with self.assertRaises(FileExistsError): m.execute(session,'sha','artifact',ack=m.ACK,approved_at=time.time())
            spawn.assert_called_once()


class RecordingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.session = self.root / 'test303'; self.session.mkdir()
        self.at = m.datetime.now(m.timezone.utc).isoformat()
        self.records = [dict(role=role, pid=9001+i, started_at=self.at,
            argv=['/usr/sbin/screencapture', '-x', '-l', str(625+i), '-v', '-V', '120', str(self.session / 'formal' / (role+'.mov'))])
            for i, role in enumerate(('Otty', 'MAC-camera-preview'))]
        self.obj = dict(method='live system timer events', seconds=120, recorders=self.records)

    def check(self):
        raw = json.dumps(self.obj).encode(); (self.session / 'formal-RECORDERS.READY.json').write_bytes(raw)
        with patch.object(m, 'SESSIONS', self.root), patch.object(m, 'require_process_argv') as query:
            m.recording_gate(self.session, hashlib.sha256(raw).hexdigest())
            self.assertEqual(query.call_args_list, [unittest.mock.call(r['pid'], r['argv']) for r in self.records])

    def test_two_live_recorders(self): self.check()

    def test_wrong_recorder_count(self):
        self.obj['recorders'] = self.records[:1]
        with self.assertRaises(m.core.Rejected): self.check()

    def test_same_pid_or_window_rejected(self):
        self.records[1]['pid'] = self.records[0]['pid']
        with self.assertRaises(m.core.Rejected): self.check()
        self.records[1]['pid'] += 1; self.records[1]['argv'][3] = '625'
        with self.assertRaises(m.core.Rejected): self.check()

    def test_audio_or_other_output_rejected(self):
        self.records[0]['argv'][1] = '-g'
        with self.assertRaises(m.core.Rejected): self.check()
        self.records[0]['argv'][1] = '-x'; self.records[0]['argv'][-1] = '/tmp/other.mov'
        with self.assertRaises(m.core.Rejected): self.check()

    def test_insufficient_time_rejected(self):
        self.obj['seconds'] = 50
        with self.assertRaises(m.core.Rejected): self.check()

    def test_pid_command_drift_rejected(self):
        raw = json.dumps(self.obj).encode(); (self.session / 'formal-RECORDERS.READY.json').write_bytes(raw)
        with patch.object(m, 'SESSIONS', self.root), patch.object(m, 'require_process_argv', side_effect=m.IdentityUnavailable('sensitive argv not logged')):
            with self.assertRaises(m.core.Rejected): m.recording_gate(self.session, hashlib.sha256(raw).hexdigest())

    def test_sha_drift_rejected(self):
        (self.session / 'formal-RECORDERS.READY.json').write_text('{}')
        with patch.object(m, 'SESSIONS', self.root):
            with self.assertRaises(m.core.Rejected): m.recording_gate(self.session, '0'*64)


class AcquisitionTests(unittest.TestCase):
    def test_open_preconfigures_lines_once_while_closed(self):
        events = []
        class Port:
            def __init__(self, **kw): events.append(('create', kw)); self.is_open = False
            def __setattr__(self, key, value):
                if key in ('dtr', 'rts', 'port'): events.append((key, value, getattr(self, 'is_open', False)))
                object.__setattr__(self, key, value)
            def open(self): events.append(('open',)); self.is_open = True
            def close(self): events.append(('close',)); self.is_open = False
        with patch('serial.Serial', Port), patch.object(m, 'version', side_effect=lambda n: {'pyserial':'3.5','esptool':'5.6.0'}[n]):
            p = m.open_cdc('/dev/cu.usbmodemFAKE')
        self.assertEqual(events[1:5], [('dtr',False,False), ('rts',False,False), ('port','/dev/cu.usbmodemFAKE',False), ('open',)])
        self.assertTrue(events[0][1]['exclusive']); self.assertIsNone(events[0][1]['port'])
        p.close()

    def test_open_failure_closes_without_retry(self):
        p = Mock(); p.open.side_effect = TimeoutError('sensitive-not-logged')
        with patch('serial.Serial', return_value=p), patch.object(m, 'version', side_effect=['3.5','5.6.0']):
            with self.assertRaises(TimeoutError): m.open_cdc('/dev/cu.usbmodemFAKE')
        p.open.assert_called_once(); p.close.assert_called_once()

    def test_version_rejected_before_serial_construction(self):
        with patch('serial.Serial') as ctor, patch.object(m, 'version', return_value='other'):
            with self.assertRaises(m.core.Rejected): m.open_cdc('fake')
            ctor.assert_not_called()

    def test_inventory_requires_unique_identity(self):
        with patch.object(m.sys, 'platform', 'darwin'), patch('serial.tools.list_ports.comports', return_value=[]):
            with self.assertRaises(m.core.Rejected): m.inventory()

    def test_inventory_occupancy_and_metadata(self):
        p = Obj(vid=0x303a,pid=0x20,device='/dev/cu.usbmodemFAKE',location='fixture',serial_number='not-loggable')
        with patch.object(m.sys,'platform','darwin'), patch('serial.tools.list_ports.comports',return_value=[p]), patch.object(m.os,'lstat',return_value=Obj(st_mode=stat.S_IFCHR,st_rdev=4,st_ino=5)), patch.object(m.subprocess,'run',return_value=Obj(returncode=1,stdout='',stderr='')):
            v, ident = m.inventory(); self.assertEqual(v.ports[0].path,p.device); self.assertEqual(ident[-2:],(4,5))
        with patch.object(m.sys,'platform','darwin'), patch('serial.tools.list_ports.comports',return_value=[p]), patch.object(m.os,'lstat',return_value=Obj(st_mode=stat.S_IFCHR,st_rdev=4,st_ino=5)), patch.object(m.subprocess,'run',return_value=Obj(returncode=0,stdout='42',stderr='')):
            with self.assertRaises(m.core.Rejected): m.inventory()
            m.inventory(owner_pid=42)
            with self.assertRaises(m.core.Rejected): m.inventory(owner_pid=43)

    def test_identity_drift_closes_before_loader(self):
        port = Mock(); port.is_open = True
        inv = m.core.Inventory(0,(m.core.Port('/dev/cu.usbmodemFAKE',0x303a,0x20,False),))
        ident = ('fixture',1,2,3,4,5,6)
        with patch.object(m,'baseline',return_value=b'x'*4096), patch.object(Path,'read_bytes',return_value=b'artifact'), patch.object(m.core,'artifact'), patch.object(m,'recording_gate'), patch.object(m,'inventory',side_effect=[(inv,ident),(inv,ident[:-1]+(9,))]), patch.object(m,'open_cdc',return_value=port), patch.object(m.os,'fstat',return_value=Obj(st_rdev=5,st_ino=6)), patch.object(m.core,'PilotReader') as reader:
            with self.assertRaises(m.core.Rejected): m.acquire_and_read('fake','sha','artifact','attempt',Mock())
            reader.assert_not_called(); port.close.assert_called_once()

    def test_journal_failure_prevents_open(self):
        inv = m.core.Inventory(0,(m.core.Port('fake',0x303a,0x20,False),))
        journal = Mock(); journal.save.side_effect = OSError('disk')
        with patch.object(m,'baseline',return_value=b'x'*4096), patch.object(Path,'read_bytes',return_value=b'raw'), patch.object(m.core,'artifact'), patch.object(m,'recording_gate'), patch.object(m,'inventory',return_value=(inv,())), patch.object(m,'open_cdc') as opener:
            with self.assertRaises(OSError): m.acquire_and_read('s','sha','a','o',journal)
            opener.assert_not_called()


class SupervisorTests(unittest.TestCase):
    def spawn(self, text):
        p = subprocess.Popen([sys.executable,'-B','-c',text], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        def cleanup():
            if p.poll() is None: os.killpg(p.pid,signal.SIGKILL); p.wait(timeout=2)
        self.addCleanup(cleanup)
        return p

    def test_ordinary_process_success(self):
        r = m.supervise_process(self.spawn('pass'), seconds=2)
        self.assertEqual(r['returncode'],0); self.assertFalse(r['timed_out']); self.assertFalse(r['deployment_ready'])

    def test_nonzero_not_success(self):
        r = m.supervise_process(self.spawn('raise SystemExit(7)'), seconds=2)
        self.assertEqual(r['returncode'],7); self.assertFalse(r['timed_out'])

    def test_hard_timeout_kills_ignoring_term_and_reaps(self):
        p = self.spawn('import signal,time; signal.signal(signal.SIGTERM,signal.SIG_IGN); time.sleep(20)')
        start = time.monotonic(); r = m.supervise_process(p, seconds=.3)
        self.assertTrue(r['timed_out']); self.assertLess(time.monotonic()-start,2)
        self.assertIsNotNone(p.poll()); self.assertEqual(r['device_state'],'unknown_stub_may_remain_running')

    def test_invalid_bound_kills_owned_child(self):
        p = self.spawn('import time; time.sleep(20)')
        with self.assertRaises(m.core.Rejected): m.supervise_process(p, seconds=float('nan'))
        self.assertIsNotNone(p.poll())

    def test_never_kills_foreign_group(self):
        p = Mock(pid=12345); p.poll.return_value=None
        with patch.object(m.os,'getpgid',return_value=67890), patch.object(m.os,'killpg') as kill:
            with self.assertRaises(m.core.Rejected): m.supervise_process(p)
            kill.assert_not_called()


if __name__ == '__main__': unittest.main()
