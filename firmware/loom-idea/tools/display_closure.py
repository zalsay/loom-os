"""Audit retained display inputs and stage inert source copies, never execute them.

This is the historical configured REQUIRES graph, not a fresh IDEA resolution,
an SDK install, a relocatable build, or a hardware provider readiness check.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import stat

PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT.parents[1]
PIN_FILE = Path(__file__).with_name('display_closure.pins.json')
PIN_SHA256 = 'c56ee8daae7f0219c1cfcb66b4a8c4fefb9aef9c7e119bdf59bae284889f6794'
EDGES = ('reqs', 'priv_reqs', 'managed_reqs', 'managed_priv_reqs')

def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()

def relative(name):
    p = PurePosixPath(name)
    if not name or p.is_absolute() or '..' in p.parts or str(p) != name or name == '.' or '\\' in name:
        raise ValueError('Non-canonical relative path')
    return p

def regular(path):
    path = Path(path).absolute()
    if path != path.resolve() or not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError('Regular canonical file required: '+str(path))
    return dict(bytes=path.stat().st_size, sha256=sha(path))

def inspect_tree(path):
    path = Path(path).absolute()
    if path != path.resolve() or not path.is_dir():
        raise ValueError('Canonical directory required')
    files = {}
    for file in sorted(path.rglob('*')):
        mode = file.lstat().st_mode
        if stat.S_ISDIR(mode):
            if file != file.resolve(): raise ValueError('Linked directory')
        elif stat.S_ISREG(mode):
            files[file.relative_to(path).as_posix()] = regular(file)
        else:
            raise ValueError('Symlink/special file not allowed: '+str(file))
    return files

def tree_summary(files):
    body = json.dumps(files, sort_keys=True, separators=(',', ':')).encode()
    return dict(files=len(files), bytes=sum(v['bytes'] for v in files.values()),
                sha256=hashlib.sha256(body).hexdigest())

def closure(graph, roots, common=()):
    if not roots or len(set(roots)) != len(roots): raise ValueError('Distinct roots required')
    if not isinstance(common, (list, tuple)): raise ValueError('Invalid common requirements')
    pending, seen = list(roots)+list(common), set()
    while pending:
        name = pending.pop()
        if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_.-]+', name) or name in ('.', '..'):
            raise ValueError('Invalid component name')
        if name in seen: continue
        if name not in graph: raise ValueError('Unresolved dependency: '+name)
        seen.add(name)
        for key in EDGES:
            values = graph[name].get(key)
            if not isinstance(values, list) or any(not isinstance(v, str) for v in values):
                raise ValueError('Invalid dependency edge list')
            pending.extend(values)
    return sorted(seen)

def load_pins():
    if regular(PIN_FILE)['sha256'] != PIN_SHA256:
        raise ValueError('Pinned catalog changed; explicit review required')
    return json.loads(PIN_FILE.read_text())

def _inspect(root, pins):
    root = Path(root).absolute()
    if root != root.resolve() or not root.is_dir() or pins['schema'] != 1:
        raise ValueError('Canonical root/schema required')
    context = {}
    for name, expected in pins['context'].items():
        relative(name)
        context[name] = regular(root/name)
        if context[name] != expected: raise ValueError('Context changed: '+name)
    graph_name = pins['graph']; relative(graph_name)
    if graph_name not in context: raise ValueError('Graph must be hash-bound')
    description = json.loads((root/graph_name).read_text())
    graph = description['build_component_info']
    names = closure(graph, pins['roots'], description['common_component_reqs'])
    if names != sorted(pins['nodes']): raise ValueError('Configured closure changed')
    sdk = root/str(relative(pins['sdk']))
    if sdk != sdk.resolve() or description['idf_path'] != str(sdk):
        raise ValueError('SDK location changed')
    components, missing, external = {}, [], set()
    for name in names:
        pin, entry = pins['nodes'][name], graph[name]
        directory = root/str(relative(pin['path']))
        if entry['dir'] != str(directory) or directory.is_relative_to(sdk) != pin['sdk']:
            raise ValueError('Component location changed: '+name)
        files = inspect_tree(directory)
        if tree_summary(files) != pin['tree']: raise ValueError('Component tree changed: '+name)
        components[name] = dict(path=pin['path'], sdk=pin['sdk'], version=pin['version'],
            files=files, tree=pin['tree'], edges={k:entry[k] for k in EDGES})
        for source in entry['sources']:
            file = Path(source)
            if not file.is_absolute() or not file.is_relative_to(root) or file != file.resolve():
                raise ValueError('Unbound/non-canonical compiled source')
            rel = str(file.relative_to(root)); relative(rel)
            if not file.exists():
                missing.append(dict(component=name, path=rel))
            elif file.is_relative_to(directory):
                if str(file.relative_to(directory)) not in files: raise ValueError('Source not bound by tree')
            else:
                if rel not in context: raise ValueError('Unbound external generated source: '+rel)
                external.add(rel)
    if missing != pins['missing_sources']: raise ValueError('Missing-source set changed; review/regenerate separately')
    return dict(schema=1, provenance=pins['provenance'], roots=pins['roots'], graph=graph_name,
        components=components, context=context, external_sources=sorted(external), missing_sources=missing,
        configured_components=len(names), sdk_components=sum(v['sdk'] for v in components.values()),
        source_files=sum(len(v['files']) for v in components.values()),
        configured_sources_complete=not missing, idea_graph_resolved=False, relocatable=False,
        compiled=False, linked=False, owner_initialized=False, runtime_ready=False, deployment_ready=False,
        device_requests=0)

def inspect_inputs():
    return _inspect(ROOT, load_pins())

def _copy_component(source, destination, expected):
    if destination.exists() or destination.is_symlink() or destination != destination.resolve():
        raise FileExistsError('New canonical component destination required')
    if inspect_tree(source) != expected: raise ValueError('Source changed before copy')
    destination.mkdir(mode=0o700)
    for name, fingerprint in expected.items():
        relative(name)
        target = destination/name
        target.parent.mkdir(parents=True, exist_ok=True)
        # Do not copy links, and never overwrite an unexpected destination.
        with (source/name).open('rb') as src, target.open('xb') as dst:
            shutil.copyfileobj(src, dst)
        if regular(target) != fingerprint: raise ValueError('Copy readback mismatch')
    if inspect_tree(destination) != expected: raise ValueError('Copied tree changed')
    if inspect_tree(source) != expected: raise ValueError('Source changed during copy')

def stage_inputs(destination):
    destination = Path(destination).absolute()
    deps = PROJECT/'.deps'
    if destination != destination.resolve() or destination.parent != deps or destination.exists() or destination.is_symlink():
        raise FileExistsError('New direct child of project .deps required; no overwrite/resume')
    report = inspect_inputs()  # All pinned inputs validated before creating stage.
    destination.mkdir(mode=0o700)  # Failure leaves a consumed directory; no cleanup/retry.
    (destination/'components').mkdir()
    copied = {}
    for name, component in report['components'].items():
        if component['sdk']: continue  # Existing SDK is referenced, never copied or changed.
        _copy_component(ROOT/component['path'], destination/'components'/name, component['files'])
        copied[name] = component['tree']
    # The old CMake/YAML paths are intentionally NOT rewritten or executed.
    report.update(stage=str(destination), staged_components=copied, stage_inert=True)
    with (destination/'STAGE.json').open('x') as stream:
        json.dump(dict(pin_sha256=PIN_SHA256, copied=copied, inert=True,
            configured_sources_complete=report['configured_sources_complete'],
            idea_graph_resolved=False, runtime_ready=False), stream, indent=2)
    return report

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage', type=Path)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    report_path = args.report.absolute()
    if report_path != report_path.resolve() or report_path.exists() or report_path.is_symlink():
        raise FileExistsError('New canonical report required')
    # Claim the report first: a failed operation remains visible, never overwritten.
    with report_path.open('x') as stream:
        try:
            report = stage_inputs(args.stage) if args.stage else inspect_inputs()
        except Exception as error:
            json.dump(dict(status='failed', exception_class=type(error).__name__,
                detail=str(error), runtime_ready=False, device_requests=0), stream, indent=2)
            raise
        json.dump(report, stream, indent=2)
    print('DISPLAY_INPUTS_VERIFIED='+str(report['configured_components'])+
        '; MISSING_CONFIGURED_SOURCES='+str(len(report['missing_sources']))+
        '; INERT_STAGE_ONLY; NOT_IDEA_RESOLVED; RUNTIME_NOT_READY; DEVICE0')

if __name__ == '__main__': main()
