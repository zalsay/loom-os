"""Local plan/dispatch binding only; the adapter is mocked in every handoff."""
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from tools import mosaico_ram_live_plan as m


class LivePlanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='loom-plan-')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.root.chmod(0o700)
        self.sessions = self.root/'sessions';self.sessions.mkdir()
        self.session = self.sessions/'one';self.session.mkdir()
        self.private = self.root/'private';self.private.mkdir(mode=0o700)
        self.artifact = self.root/'artifact.json';self.artifact.write_bytes(b'ARTIFACT_FIXTURE')
        source = self.root/'source.py';source.write_bytes(b'PUBLIC_SOURCE_FIXTURE')
        self.sources = {'source.py':hashlib.sha256(source.read_bytes()).hexdigest()}
        stack = ExitStack();self.addCleanup(stack.close)
        for owner, name, value in ((m,'ROOT',self.root),(m,'SOURCES',self.sources),
                (m,'ARTIFACT',self.artifact),(m,'PYTHON',Path(sys.executable)),
                (m.legacy,'SESSIONS',self.sessions),(m.legacy,'PRIVATE',self.private)):
            stack.enter_context(patch.object(owner,name,value))
        stack.enter_context(patch.object(m.sys,'platform','darwin'))
        stack.enter_context(patch.object(m,'version',side_effect=lambda n:{'pyserial':'3.5','esptool':'5.6.0'}[n]))
        self.baseline = stack.enter_context(patch.object(m.legacy,'baseline',return_value=b'PRIVATE_BASELINE_SENTINEL'))
        self.check_artifact = stack.enter_context(patch.object(m.legacy.core,'artifact'))
        self.dispatch = stack.enter_context(patch.object(m.staged,'execute',return_value={'status':'fake_handoff_only','deployment_ready':False}))
        self.inventory = stack.enter_context(patch.object(m.legacy,'inventory',side_effect=AssertionError('no inventory')))
        self.serial = stack.enter_context(patch.object(m.legacy,'open_cdc',side_effect=AssertionError('no serial')))
        self.gate = stack.enter_context(patch.object(m.legacy,'recording_gate',side_effect=AssertionError('plan cannot query recorders')))

    def plan(self):
        return m.prepare(self.session)

    def call(self, plan=None, sha=None, ready='a'*64, **kwargs):
        plan = self.plan() if plan is None else plan
        return m.run_approved(plan,m.digest(plan) if sha is None else sha,ready,
            ack=kwargs.get('ack',m.legacy.ACK),approved_at=kwargs.get('approved_at',time.time()))

    def test_prepare_fixed_scope_and_no_dispatch_or_private_body(self):
        p=self.plan()
        self.assertEqual((p['offset'],p['bytes'],p['passes'],p['ram_bytes']),(8192,4096,2,7716))
        self.assertEqual(p['stage_seconds'],45)
        self.assertIsNone(p['authorization_max_age_seconds'])
        self.assertFalse(p['authorization_granted']);self.assertFalse(p['deployment_ready'])
        self.assertEqual(p['attempt'],str(self.private/'one'))
        self.assertNotIn('PRIVATE_BASELINE_SENTINEL',json.dumps(p))
        for action in (self.dispatch,self.inventory,self.serial,self.gate):action.assert_not_called()
        self.assertFalse((self.private/'one').exists())

    def test_source_drift_rejected(self):
        (self.root/'source.py').write_bytes(b'CHANGED')
        with self.assertRaises(m.legacy.core.Rejected):self.plan()
        self.dispatch.assert_not_called()

    def test_artifact_drift_rejected(self):
        self.check_artifact.side_effect=m.legacy.core.Rejected('artifact drift')
        with self.assertRaises(m.legacy.core.Rejected):self.plan()
        self.baseline.assert_not_called()

    def test_baseline_failure_rejected(self):
        self.baseline.side_effect=m.legacy.core.Rejected('baseline drift')
        with self.assertRaises(m.legacy.core.Rejected):self.plan()
        self.dispatch.assert_not_called()

    def test_existing_attempt_and_dangling_link_rejected(self):
        (self.private/'one').symlink_to(self.private/'missing')
        with self.assertRaises(m.legacy.core.Rejected):self.plan()
        self.assertTrue((self.private/'one').is_symlink())

    def test_outside_session_and_symlink_rejected(self):
        with self.assertRaises(m.legacy.core.Rejected):m.prepare(self.root)
        alias=self.sessions/'alias';alias.symlink_to(self.session,target_is_directory=True)
        with self.assertRaises(m.legacy.core.Rejected):m.prepare(alias)

    def test_missing_session_and_public_private_parent_rejected(self):
        with self.assertRaises(m.legacy.core.Rejected):m.prepare(self.sessions/'missing')
        self.private.chmod(0o755)
        with self.assertRaises(m.legacy.core.Rejected):self.plan()

    def test_wrong_interpreter_or_platform_rejected(self):
        with patch.object(m,'PYTHON',Path('/wrong/python')):
            with self.assertRaises(m.legacy.core.Rejected):self.plan()
        with patch.object(m.sys,'platform','other'):
            with self.assertRaises(m.legacy.core.Rejected):self.plan()

    def test_version_drift_rejected(self):
        with patch.object(m,'version',return_value='other'):
            with self.assertRaises(m.legacy.core.Rejected):self.plan()

    def test_default_approval_rejects_before_plan_or_dispatch(self):
        with patch.object(m,'prepare') as prepare:
            with self.assertRaises(m.legacy.core.Rejected):m.run_approved({},'a'*64,'b'*64)
        prepare.assert_not_called();self.dispatch.assert_not_called()

    def test_older_authority_handoff_without_timestamp_refresh(self):
        p=self.plan();at=time.time()-86400
        self.assertEqual(self.call(p,approved_at=at)['status'],'fake_handoff_only')
        self.dispatch.assert_called_once_with(str(self.session),'a'*64,str(self.artifact),
            ack=m.legacy.ACK,approved_at=at,seconds=45)

    def test_future_authority_rejected(self):
        p=self.plan()
        with self.assertRaises(m.legacy.core.Rejected):self.call(p,approved_at=time.time()+121)
        self.dispatch.assert_not_called()

    def test_digest_and_ready_sha_rejected(self):
        p=self.plan()
        for sha,ready in [('0'*64,'a'*64),(m.digest(p),'not-a-sha')]:
            with self.assertRaises(m.legacy.core.Rejected):self.call(p,sha,ready)
        self.dispatch.assert_not_called()

    def test_rehashed_parameter_tamper_rejected(self):
        p=self.plan();p['bytes']=8192
        with self.assertRaises(m.legacy.core.Rejected):self.call(p)
        self.dispatch.assert_not_called()

    def test_input_changed_after_prepare_rejected(self):
        p=self.plan();(self.root/'source.py').write_bytes(b'CHANGED')
        with self.assertRaises(m.legacy.core.Rejected):self.call(p)
        self.dispatch.assert_not_called()

    def test_exact_handoff_once(self):
        p=self.plan();at=time.time()
        report=self.call(p,approved_at=at)
        self.assertEqual(report['status'],'fake_handoff_only')
        self.dispatch.assert_called_once_with(str(self.session),'a'*64,str(self.artifact),
            ack=m.legacy.ACK,approved_at=at,seconds=45)

    def test_failed_or_raised_adapter_not_retried(self):
        self.dispatch.return_value={'status':'failed_no_retry','deployment_ready':False}
        self.assertEqual(self.call()['status'],'failed_no_retry')
        self.dispatch.assert_called_once();self.dispatch.reset_mock()
        self.dispatch.side_effect=RuntimeError('fixture')
        with self.assertRaises(RuntimeError):self.call()
        self.dispatch.assert_called_once()

    def test_noncanonical_numeric_plan_and_invalid_plan_rejected(self):
        p=self.plan();p['passes']=2.0
        with self.assertRaises(m.legacy.core.Rejected):self.call(p)
        with self.assertRaises(m.legacy.core.Rejected):m.digest([])


class PlanCliRejectionTests(unittest.TestCase):
    def cli(self,args):
        return subprocess.run([sys.executable,'-B','-m','tools.mosaico_ram_live_plan',*args],
            cwd=Path(__file__).resolve().parents[2],env={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin',
            'PYTHONDONTWRITEBYTECODE':'1'},stdin=subprocess.DEVNULL,capture_output=True,
            text=True,timeout=5)

    def test_no_execution_cli(self):
        r=self.cli(['--execute'])
        self.assertEqual(r.returncode,2)
        self.assertEqual(r.stdout,'')

    def test_outside_plan_rejected_without_detail(self):
        r=self.cli(['--plan','/private/tmp'])
        self.assertEqual(r.returncode,2)
        self.assertEqual(r.stderr,'Offline plan rejected; no device dispatch.\n')
        self.assertEqual(r.stdout,'')


if __name__=='__main__':
    unittest.main()
