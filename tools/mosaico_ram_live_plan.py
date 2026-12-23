"""Read-only, exact-input live planning plus an explicitly authorized handoff.

The only CLI mode prints an offline plan. No CLI mode dispatches to hardware.
Plans are reviewable bindings, not permissions or a security boundary against
hostile Python. Planning/hashing happens before the device-stage deadline.
"""
from __future__ import annotations

import argparse
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
import stat
import sys

from tools import mosaico_ram_staged_launcher as staged

legacy = staged.legacy
ROOT = legacy.ROOT
PYTHON = ROOT / 'firmware/.build-cache/idf-tools/python_env/idf6.2_py3.12_env/bin/python'
ARTIFACT = ROOT / ('firmware/.build-cache/idf-tools/python_env/idf6.2_py3.12_env/'
    'lib/python3.12/site-packages/esptool/targets/stub_flasher/2/esp32s31.json')
SOURCES = {
    'tools/mosaico_ram_reader.py': 'ea2ea4f12c50e32d26c3ff71430b6794a3c1676962f00c8f0dd749347cd7ca26',
    'tools/mosaico_ram_launcher.py': '185f75ab93983b4f94e1eb84a3aba64c2d68e4cc9bb770cb2f55179514c04cdc',
    'tools/mosaico_process_identity.py': 'f67d116fb1de11e269d1441a482fae8cf4e311974c53bb7f773168964d696507',
    'tools/mosaico_stage_deadline.py': '1b24465e7a78f676bad7eedb6bff555d66f4e4f7ca2a925d13646483c6132cdc',
    'tools/mosaico_ram_staged_launcher.py': '2327f26c2ee9e01fd3e69615664491edbb26ca3aaa4376cb8a782f85f02f4dfe',
}


def digest(plan):
    if type(plan) is not dict:
        raise legacy.core.Rejected('plan object required')
    raw = json.dumps(plan, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
    if len(raw) > 32768:
        raise legacy.core.Rejected('plan size')
    return hashlib.sha256(raw).hexdigest()


def prepare(session):
    """Verify only local inputs and return a data-only, session-bound plan.

    No USB enumeration, recorder process query, serial access, mkdir, request
    consumption or adapter dispatch. Baseline bytes are never returned/logged.
    """
    if sys.platform != 'darwin' or Path(sys.executable) != PYTHON:
        raise legacy.core.Rejected('dedicated Darwin Python required')
    if version('pyserial') != '3.5' or version('esptool') != '5.6.0':
        raise legacy.core.Rejected('tool version drift')
    folder = Path(session)
    if (folder.parent != legacy.SESSIONS or folder.resolve() != folder or
            not folder.is_dir() or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', folder.name)):
        raise legacy.core.Rejected('plan session boundary')
    parent = legacy.PRIVATE
    if parent.resolve() != parent or stat.S_IMODE(parent.stat().st_mode) != 0o700:
        raise legacy.core.Rejected('plan private parent')
    attempt = parent / folder.name
    if os.path.lexists(attempt):
        raise legacy.core.Rejected('attempt already exists')
    for name, sha in SOURCES.items():
        p = ROOT / name
        if p.is_symlink() or hashlib.sha256(p.read_bytes()).hexdigest() != sha:
            raise legacy.core.Rejected('reviewed source drift')
    legacy.core.artifact(ARTIFACT.read_bytes())
    legacy.baseline()
    return dict(schema=1, status='offline_plan_only', authorization_granted=False,
        session=str(folder), attempt=str(attempt), python=str(PYTHON),
        artifact=str(ARTIFACT), artifact_sha256=legacy.core.ARTIFACT_SHA,
        source_sha256=dict(SOURCES),
        planner_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        tool_versions={'esptool':'5.6.0','pyserial':'3.5'},
        baseline_sha256=legacy.core.BASELINE_299_SHA,
        offset=legacy.core.OFFSET, bytes=legacy.core.SIZE, passes=2,
        ram_bytes=sum(segment[2] for segment in legacy.core.SEGMENTS),
        stage_seconds=legacy.HARD_SECONDS, authorization_max_age_seconds=None,
        recording_tail_seconds=15, recording_roles=['Otty','MAC-camera-preview'],
        ack=legacy.ACK, reset=False, flash_write=False, retry=False,
        deployment_ready=False)


def run_approved(plan, plan_sha, ready_sha, *, ack=None, approved_at=None):
    """Future live caller only; no defaults authorize dispatch, never retry.

    The caller must obtain the actual user's bounded RAM/CDC-risk approval,
    pin the current ready evidence and use a clean single-threaded host.
    Read-only plan validation is outside staged.execute's 45-second budget.
    The existing adapter rechecks all device gates within that budget.
    """
    legacy.authorization(ack, approved_at)
    if (not isinstance(plan_sha, str) or not re.fullmatch(r'[0-9a-f]{64}', plan_sha) or
            not isinstance(ready_sha, str) or not re.fullmatch(r'[0-9a-f]{64}', ready_sha)):
        raise legacy.core.Rejected('plan and recording SHA required')
    if digest(plan) != plan_sha:
        raise legacy.core.Rejected('plan digest mismatch')
    current = prepare(plan.get('session', ''))
    if digest(current) != plan_sha:
        raise legacy.core.Rejected('plan no longer matches reviewed inputs')
    return staged.execute(current['session'], ready_sha, current['artifact'],
        ack=ack, approved_at=approved_at, seconds=current['stage_seconds'])


def main(argv=None):
    parser = argparse.ArgumentParser(description='Offline RAM pilot plan only; no device dispatch CLI')
    parser.add_argument('--plan', required=True, metavar='EXISTING_SESSION')
    args = parser.parse_args(argv)
    try:
        plan = prepare(args.plan)
        print(json.dumps({'plan':plan,'plan_sha256':digest(plan)}, sort_keys=True))
        return 0
    except Exception:
        print('Offline plan rejected; no device dispatch.', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
