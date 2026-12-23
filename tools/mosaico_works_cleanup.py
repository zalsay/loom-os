"""Explicit old Works uninstall. No recursive delete, upload, run, or restart.

Caller pins source/local snapshots, enforces a fresh dual-recording gate, and
persists a verified recovery archive BEFORE the first destructive request.
"""
from __future__ import annotations
import hashlib
import http.client
import json
import re
import time
from urllib.parse import quote

TARGETS = {
    'loom_probe_f196f65b6610': 'scripts/probe.lua',
    'loom_check_2b46639ae17e': 'scripts/check.lua',
    'loom_diag_4323d2f2cd46': 'scripts/diagnose.lua',
    'loom_slot_c380504c30c0': 'scripts/diagnose.lua',
    'loom_slot_v2_c3790771bee8': 'scripts/diagnose.lua',
    'loom_backup_06078511e788': 'scripts/export.lua',
}
NEW = 'loom_backup_preflight_2f3e1201baa7'
MAX_BODY = 128 * 1024

class Stop(Exception):
    pass

def require(value, code):
    if not value:
        raise Stop(code)

def sha(body):
    return hashlib.sha256(body).hexdigest()

def decode(body):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, 'duplicate_json')
            result[key] = value
        return result
    try:
        return json.loads(body, object_pairs_hook=unique)
    except Stop:
        raise
    except Exception:
        raise Stop('invalid_json') from None

def list_route(path):
    return '/api/files?path=' + quote(path, safe='')

def delete_route(path):
    # No recursive flag; unexpected new files prevent directory removal.
    return list_route(path)

def contract(expected, new_files, source):
    require(isinstance(expected, dict) and set(expected) == set(TARGETS), 'target_set')
    require(isinstance(source, str) and source.startswith('/nand/') and
            all(p not in ('', '.', '..') for p in source.split('/')[1:]) and
            '\\' not in source, 'source_contract')
    for app, script in TARGETS.items():
        path = '/nand/apps/' + app
        require(source != path and not source.startswith(path + '/'), 'source_protected')
        files = expected[app]
        require(isinstance(files, dict) and set(files) == {'launcher.json', script}, 'file_set')
        for value in files.values():
            require(isinstance(value, bytes) and 0 < len(value) <= MAX_BODY, 'file_bytes')
        launcher = decode(files['launcher.json'])
        require(launcher.get('id') == app and launcher.get('entry') == script, 'launcher_contract')
    require(isinstance(new_files, dict) and set(new_files) == {'launcher.json', 'scripts/preflight.lua'},
            'new_file_set')
    require(decode(new_files['launcher.json']).get('id') == NEW and
            all(isinstance(b, bytes) and 0 < len(b) <= MAX_BODY for b in new_files.values()), 'new_contract')

def routes():
    gets = {'/api/status', list_route('/apps')}
    deletes = set()
    for app, script in TARGETS.items():
        path = '/apps/' + app
        gets |= {list_route(path), list_route(path + '/scripts')}
        for name in ('launcher.json', script):
            gets.add('/files' + path + '/' + name)
            deletes.add(delete_route(path + '/' + name))
        deletes |= {delete_route(path + '/scripts'), delete_route(path)}
    for name in ('launcher.json', 'scripts/preflight.lua'):
        gets.add('/files/apps/' + NEW + '/' + name)
    return gets, deletes

class HTTP:
    """Fixed host, allowlisted routes, complete bounded bodies, no retries."""
    def __init__(self, guard, persist, connection_factory=None):
        self.guard, self.persist = guard, persist
        self.factory = connection_factory or http.client.HTTPConnection
        self.gets, self.deletes = routes()
        self.started = time.monotonic()
        self.events = []

    def request(self, method, path):
        require((method == 'GET' and path in self.gets) or
                (method == 'DELETE' and path in self.deletes), 'route_refused')
        self.guard()
        require(len(self.events) < 100 and time.monotonic() - self.started < 160, 'budget_exceeded')
        event = {'method': method, 'path': path, 'state': 'attempted_unknown'}
        self.events.append(event)
        self.persist({'phase': 'request', 'events': self.events})  # fsync before DELETE
        connection = None
        try:
            connection = self.factory('10.0.0.129', 80, timeout=min(4, 160-(time.monotonic()-self.started)))
            connection.request(method, path, headers={'Accept-Encoding': 'identity',
                               'Cache-Control': 'no-cache', 'Connection': 'close'})
            response = connection.getresponse()
            require(response.status not in (301,302,303,307,308,401,403), 'redirect_or_auth')
            require(response.getheader('Content-Encoding') in (None, 'identity'), 'encoded_body')
            raw = response.getheader('Content-Length')
            require(raw is None or re.fullmatch('[0-9]+', raw), 'content_length')
            length = int(raw) if raw is not None else None
            require(length is None or length <= MAX_BODY, 'oversize')
            body = bytearray()
            while length is None or len(body) < length:
                require(time.monotonic() - self.started < 160, 'deadline')
                chunk = response.read1(min(4096, MAX_BODY + 1 - len(body)))
                require(isinstance(chunk, bytes), 'body_type')
                if not chunk:
                    break
                body.extend(chunk)
                require(len(body) <= MAX_BODY, 'oversize')
            require(length is None or (len(body) == length and getattr(response, 'length', None) in (None, 0)),
                    'incomplete_body')
            event.update(state='received', status=response.status, bytes=len(body), sha256=sha(body))
            self.persist({'phase': 'request', 'events': self.events})
            return response.status, bytes(body)
        except Stop:
            raise
        except Exception:
            raise Stop('transport_failed_no_retry') from None
        finally:
            if connection is not None:
                connection.close()

def listing(http, path):
    status, body = http.request('GET', list_route(path))
    require(status == 200, 'listing_status')
    value = decode(body)
    require(isinstance(value, dict) and value.get('path') == path and
            isinstance(value.get('entries'), list), 'listing_contract')
    result = {}
    for item in value['entries']:
        require(isinstance(item, dict), 'entry_type')
        name = item.get('name')
        require(isinstance(name, str) and name not in ('', '.', '..') and '/' not in name and
                '\\' not in name and name not in result and item.get('path') == path + '/' + name and
                type(item.get('is_dir')) is bool, 'entry_contract')
        result[name] = item
    return result

def read(http, path, expected):
    status, body = http.request('GET', '/files' + path)
    require(status == 200 and body == expected, 'content_mismatch')
    return body

def snapshot(http, app, files):
    root = '/apps/' + app
    top, scripts = listing(http, root), listing(http, root + '/scripts')
    script = TARGETS[app]
    require({'launcher.json', 'scripts'} <= set(top) and top['scripts']['is_dir'] is True and
            top['launcher.json']['is_dir'] is False and
            script.split('/')[1] in scripts and
            scripts[script.split('/')[1]]['is_dir'] is False, 'unexpected_app_structure')
    for name, expected in files.items():
        item = top['launcher.json'] if name == 'launcher.json' else scripts[name.split('/')[1]]
        require(type(item.get('size')) is int and item['size'] == len(expected), 'size_mismatch')
        read(http, root + '/' + name, expected)
    return top, scripts

def perform(http, expected, new_files, source, archive):
    """archive must durably store and independently read back ALL twelve files."""
    contract(expected, new_files, source)
    status, body = http.request('GET', '/api/status')
    state = decode(body)
    require(status == 200 and state.get('wifi_connected') is True and
            state.get('storage_base_path') == '/nand', 'device_identity')
    before = listing(http, '/apps')
    require(all(app in before and before[app]['is_dir'] is True for app in TARGETS) and
            NEW in before and before[NEW]['is_dir'] is True, 'app_inventory')
    others = {k:v for k,v in before.items() if k not in TARGETS}
    originals = {app: snapshot(http, app, files) for app, files in expected.items()}
    for name, body in new_files.items():
        read(http, '/apps/' + NEW + '/' + name, body)
    archive(expected)  # any failure here means ZERO DELETE requests
    remaining = dict(before)
    retained = []
    for app, files in expected.items():
        current = snapshot(http, app, files)  # compare again immediately before deletion
        require(current == originals[app], 'auxiliary_metadata_changed')
        top, scripts = current
        root = '/apps/' + app
        script = TARGETS[app].split('/')[1]
        keep_scripts = {k:v for k,v in scripts.items() if k != script}
        keep_top = {k:v for k,v in top.items() if k != 'launcher.json' and (k != 'scripts' or keep_scripts)}
        removals = ['launcher.json', TARGETS[app]]
        if not keep_scripts:
            removals.append('scripts')
        if not keep_top:
            removals.append('')
        for name in removals:
            path = root + ('/' + name if name else '')
            status, body = http.request('DELETE', delete_route(path))
            value = decode(body)
            require(status == 200 and isinstance(value, dict) and value.get('ok') is True, 'delete_failed_no_retry')
        if keep_scripts:
            require(listing(http, root + '/scripts') == keep_scripts, 'auxiliary_scripts_changed')
        if keep_top:
            require(listing(http, root) == keep_top, 'auxiliary_files_changed')
            retained.append(app)
        else:
            del remaining[app]
        require(listing(http, '/apps') == remaining, 'inventory_changed')
    final = listing(http, '/apps')
    require({k:v for k,v in final.items() if k not in TARGETS} == others and final == remaining, 'non_targets_changed')
    for name, body in new_files.items():
        read(http, '/apps/' + NEW + '/' + name, body)
    return {'phase': 'old_works_files_removed', 'removed': list(expected), 'removed_count': len(expected),
            'factory_and_non_targets_preserved': True, 'recoverable': True,
            'auxiliary_directories_retained': retained, 'reports': 'preserved_not_read',
            'registry_refresh': 'not_requested', 'restart': 'not_run', 'new_app': 'uploaded_not_run'}

class LauncherHTTP(HTTP):
    """Narrower Works-entry removal; cannot read or delete any old Lua/report."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.gets = {'/api/status', list_route('/apps')}
        self.deletes = set()
        for app in TARGETS:
            path = '/apps/' + app
            self.gets |= {list_route(path), '/files' + path + '/launcher.json'}
            self.deletes.add(delete_route(path + '/launcher.json'))
        self.gets |= {'/files/apps/' + NEW + '/' + name for name in ('launcher.json', 'scripts/preflight.lua')}

def remove_launchers(http, expected, new_files, source, archive):
    """Remove exactly six verified manifests; keep all scripts/reports/directories."""
    contract(expected, new_files, source)
    status, body = http.request('GET', '/api/status')
    state = decode(body)
    require(status == 200 and state.get('wifi_connected') is True and
            state.get('storage_base_path') == '/nand', 'device_identity')
    before = listing(http, '/apps')
    require(all(app in before and before[app]['is_dir'] is True for app in TARGETS) and
            NEW in before and before[NEW]['is_dir'] is True, 'app_inventory')
    def snapshot_launcher(app):
        root = '/apps/' + app
        entries = listing(http, root)
        require('launcher.json' in entries and entries['launcher.json']['is_dir'] is False,
                'launcher_not_regular')
        read(http, root + '/launcher.json', expected[app]['launcher.json'])
        return entries
    originals = {app: snapshot_launcher(app) for app in TARGETS}
    for name, body in new_files.items():
        read(http, '/apps/' + NEW + '/' + name, body)
    archive({app: {'launcher.json': files['launcher.json']} for app, files in expected.items()})
    for app in TARGETS:
        root = '/apps/' + app
        require(snapshot_launcher(app) == originals[app], 'auxiliary_metadata_changed')
        status, body = http.request('DELETE', delete_route(root + '/launcher.json'))
        value = decode(body)
        require(status == 200 and isinstance(value, dict) and value.get('ok') is True, 'delete_failed_no_retry')
        require(listing(http, root) == {k:v for k,v in originals[app].items() if k != 'launcher.json'},
                'auxiliary_files_changed')
    final = listing(http, '/apps')
    require(set(final) == set(before) and
            all(final[app]['is_dir'] is True for app in TARGETS) and
            {k:v for k,v in final.items() if k not in TARGETS} ==
            {k:v for k,v in before.items() if k not in TARGETS}, 'non_targets_changed')
    for name, body in new_files.items():
        read(http, '/apps/' + NEW + '/' + name, body)
    return {'phase': 'old_works_launchers_removed', 'removed': list(TARGETS), 'removed_count': 6,
            'scope': 'launcher_only', 'scripts_and_reports': 'preserved_not_read',
            'factory_and_non_targets_preserved': True, 'recoverable': True,
            'registry_refresh': 'not_requested', 'restart': 'not_run', 'new_app': 'uploaded_not_run'}
