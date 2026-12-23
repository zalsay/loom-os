"""Opt-in full-stage supervisor for the existing constrained RAM worker.

Import is inert; no public execution CLI. This is an accidental-use gate, not
isolation against hostile callbacks/Python. Never pass legacy execute() here:
its detached worker is incompatible with the outer process-group supervisor.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading

from tools import mosaico_ram_launcher as legacy
from tools import mosaico_stage_deadline as deadline


def execute(session, ready_sha, artifact_path, *, ack=None, approved_at=None,
            seconds=legacy.HARD_SECONDS):
    """One prepare/launch/work/verify attempt, all under one outer deadline.

    Requires a single Python thread on its main thread. Native extension
    threads are not detected; callers must use a clean single-threaded host.
    No serial IO, journal IO or acceptance runs in the calling process.
    Failed or killed attempts retain their private partial files. No retries,
    automatic device reset or cleanup/deletion of an attempt are performed.
    """
    if (threading.current_thread() is not threading.main_thread() or
            threading.active_count() != 1):
        raise legacy.core.Rejected('single-threaded main caller required')
    if type(seconds) not in (int, float) or not 0 < seconds <= legacy.HARD_SECONDS:
        raise legacy.core.Rejected('stage supervisor bound')
    state = {}

    def guarded(callback):
        def run():
            try:
                callback()
            except BaseException as exc:
                journal = state.get('journal')
                if journal is not None:
                    try:
                        journal.save('supervisor-failure.json', {
                            'status': 'failed_unknown_device_state_no_retry',
                            'error_type': type(exc).__name__})
                    finally:
                        journal.close()
                        state.pop('journal', None)
                raise
        return run

    def prepare():
        legacy.authorization(ack, approved_at)
        folder = Path(session)
        legacy.recording_gate(folder, ready_sha)
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', folder.name):
            raise legacy.core.Rejected('session name')
        legacy.baseline()
        legacy.core.artifact(Path(artifact_path).read_bytes())
        attempt = legacy.PRIVATE / folder.name
        journal = legacy.Journal(attempt)
        state.update(attempt=attempt, journal=journal)
        journal.save('request.json', dict(session=str(folder), ready_sha=ready_sha,
            artifact_path=str(Path(artifact_path).resolve()), ack=ack,
            approved_at=approved_at))

    def launch():
        # The stage leader owns the fresh group; worker must inherit it.
        if os.getpgrp() != os.getpid():
            raise legacy.core.Rejected('stage process group boundary')
        state['journal'].save('launching.json', {
            'status': 'worker_launch_attempted', 'device_state': 'unknown'})
        env = {'PATH': '/usr/bin:/bin:/usr/sbin:/sbin',
               'PYTHONDONTWRITEBYTECODE': '1'}
        state['proc'] = subprocess.Popen([
            sys.executable, '-B', '-m', 'tools.mosaico_ram_launcher',
            '--worker', str(state['attempt'])], cwd=legacy.ROOT, env=env,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, close_fds=True, start_new_session=False)

    def work():
        # No nested process-group supervisor: the outer one covers even Popen
        # and this wait, and kills inherited descendants after leader exit.
        if state['proc'].wait() != 0:
            raise legacy.core.Rejected('worker failed')

    def verify():
        attempt = state['attempt']
        result = json.loads(legacy.private_read(attempt / 'worker-result.json', 32768))
        one = legacy.private_read(attempt / 'reads/pass1.bin', legacy.core.SIZE)
        two = legacy.private_read(attempt / 'reads/pass2.bin', legacy.core.SIZE)
        if (result['status'] != 'fixed_pilot_verified_against_supplied_baseline' or
                result['reference_is_session299'] is not True or
                one != two or one != legacy.baseline()):
            raise legacy.core.Rejected('worker result not verified')
        # Recheck recording and authority after readback, inside the deadline.
        legacy.authorization(ack, approved_at)
        legacy.recording_gate(Path(session), ready_sha, budget=0)
        journal = state['journal']
        journal.save('supervisor-result.json', {
            'status': 'fixed_RAM_pilot_verified_against_session299',
            'deployment_ready': False})
        journal.close()
        state.pop('journal')

    report = deadline.run_stages(dict(zip(deadline.PHASES,
        map(guarded, (prepare, launch, work, verify)))), seconds=seconds)
    report['status'] = ('fixed_RAM_pilot_verified_against_session299'
        if report['status'] == 'stages_verified'
        else 'failed_unknown_device_state_no_retry')
    report['device_state'] = 'unknown_stub_may_remain_running'
    return report
