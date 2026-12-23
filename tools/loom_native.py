"""Single-attempt native control. Run inside an authorized dual-recording task."""
import argparse
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import urllib.request

try:
    from .loom_pair import NoRedirect
except ImportError:
    from loom_pair import NoRedirect

ORIGIN = 'http://10.0.0.129'


def read_credential(path):
    path = Path(path)
    if path.parent.is_symlink() or path.parent.stat().st_mode & 0o077:
        raise ValueError('private credential directory required')
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError('private owned credential file required')
        raw = stream.read(1025)
    if len(raw) > 1024:
        raise ValueError('oversized credential')
    value = json.loads(raw)
    if (not isinstance(value, dict) or set(value) != {'schema', 'device', 'token'} or
            value['schema'] != 1 or value['device'] not in (ORIGIN, ORIGIN + '/') or
            not isinstance(value['token'], str) or not re.fullmatch(r'[A-Za-z0-9]{4}', value['token'])):
        raise ValueError('invalid credential or unexpected target')
    return value['token']


def recording_guard(session):
    session = Path(session).resolve(strict=True)
    archive = Path(__file__).resolve().parents[1] / 'copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录'
    if session.parent != archive or (session / 'session.json').is_symlink():
        raise ValueError('unexpected live session')
    state = json.loads((session / 'session.json').read_text())
    formal = state.get('recordings', {}).get('formal', {})
    setup = state.get('config', {})
    if state.get('status') != 'recording' or not formal.get('both_ready_at'):
        raise ValueError('formal dual recording required')
    for role, window in [('screen', setup.get('window_id')), ('camera', setup.get('camera_window_id'))]:
        command = subprocess.check_output(['/bin/ps', '-p', str(formal.get(role + '_pid')), '-o', 'command='], text=True, timeout=2)
        if (not window or 'screencapture' not in command or ('-l %s' % window) not in command or
                str(session / '原始素材') not in command):
            raise ValueError('recording process mismatch')


def invoke(credential, session, action='status', request_id=None, params=None):
    params = {} if params is None else params
    if action not in ('status', 'runtime.start', 'input.tap', 'device.restart'):
        raise ValueError('unknown action')
    if action != 'status' and (not isinstance(request_id, str) or not re.fullmatch(r'[1-9][0-9]{0,9}', request_id) or int(request_id) > 2147483647):
        raise ValueError('canonical increasing request ID required')
    if action == 'input.tap':
        if (not isinstance(params, dict) or set(params) not in ({'x', 'y'}, {'x', 'y', 'hold_ms'}) or
                any(type(params[k]) is not int or not 0 <= params[k] <= 65535 for k in ('x', 'y')) or
                type(params.get('hold_ms', 32)) is not int or not 16 <= params.get('hold_ms', 32) <= 250):
            raise ValueError('invalid tap')
    elif params != {}:
        raise ValueError('no parameters allowed')
    token = read_credential(credential)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def send(path, data=None):
        recording_guard(session)
        request = urllib.request.Request(ORIGIN + path, data=None if data is None else json.dumps(data).encode(),
                                         headers={'Content-Type': 'application/json'}, method='GET' if data is None else 'POST')
        with opener.open(request, timeout=5) as response:
            raw = response.read(8193)
        if len(raw) > 8192:
            raise ValueError('oversized response')
        return json.loads(raw)

    current = send('/api/loom/native/status')
    if (not isinstance(current, dict) or current.get('schema') != 1 or
            not isinstance(current.get('boot_id'), str) or not re.fullmatch(r'[0-9a-f]{16}', current['boot_id'])):
        raise ValueError('native status unavailable')
    if action == 'status':
        allowed = {'schema','boot_id','boot_ready','submission_attempted','bootstrap_submitted','touch_available','width','height','completion'}
        return {k:v for k,v in current.items() if k in allowed}
    if action == 'input.tap':
        if (current.get('touch_available') is not True or type(current.get('width')) is not int or
                type(current.get('height')) is not int or params['x'] >= current['width'] or params['y'] >= current['height']):
            raise ValueError('touch unavailable or coordinates outside current display')
    if action == 'runtime.start' and (current.get('boot_ready') is not True or current.get('submission_attempted') is not False):
        raise ValueError('boot not ready or submission already attempted')
    result = send('/api/loom/native/control', {'token':token,'id':request_id,'boot_id':current['boot_id'],'action':action,'params':params})
    expected = {'input.tap':'injected_not_verified','runtime.start':'submitted_not_ui_ready','device.restart':'restart_requested_not_verified'}[action]
    if not isinstance(result, dict) or result.get('accepted') is not True or result.get('id') != request_id or result.get('completion') != expected:
        raise ValueError('unconfirmed response; do not retry')
    return {k:result[k] for k in ('id','accepted','completion')}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--credential', required=True, type=Path)
    parser.add_argument('--live-session', required=True, type=Path)
    parser.add_argument('--id', help='new increasing native ID; never reuse after a timeout')
    parser.add_argument('action', choices=['status','runtime.start','input.tap','device.restart'])
    parser.add_argument('--x', type=int)
    parser.add_argument('--y', type=int)
    parser.add_argument('--hold-ms', type=int, default=32)
    args = parser.parse_args()
    params = dict(x=args.x,y=args.y,hold_ms=args.hold_ms) if args.action == 'input.tap' else {}
    try:
        result = invoke(args.credential,args.live_session,args.action,args.id,params)
    except Exception:
        raise SystemExit('操作未确认；没有自动重试。先查看画面/状态，不要盲目再次点按或重启。') from None
    print(json.dumps(result,ensure_ascii=False))


if __name__ == '__main__':
    main()
