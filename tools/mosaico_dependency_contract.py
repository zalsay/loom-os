"""Offline, hash-bound registry-to-local manifest planning.

This module never fetches, edits a source tree/lock, accepts a graph, or starts
a build. Keep the frozen v6 graph verifier unchanged. These contracts are an
input to a future isolated relocation, not a deployment approval.
"""
import copy
import hashlib
import json
from pathlib import Path

from idf_component_tools.manifest import ComponentRequirement
from idf_component_tools.registry.api_models import DependencyResponse

from tools.mosaico_local_dependencies import inventory


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical(name):
    if not isinstance(name, str) or not name or name == 'espressif/idf':
        raise ValueError('invalid or namespaced special idf name')
    return name if name == 'idf' or '/' in name else 'espressif/' + name


def _shape(req):
    return dict(name=canonical(req.name), version=req.version or '*',
                rules=[x.model_dump(by_alias=True, exclude_none=True) for x in req.rules or []],
                matches=[x.model_dump(by_alias=True, exclude_none=True) for x in req.matches or []])


def _unique(items, key):
    result = {}
    for item in items:
        name = key(item)
        if name in result:
            raise ValueError('duplicate dependency identity: ' + name)
        result[name] = item
    return result


def load_metadata(index_path, expected_index_sha256, old_lock):
    """Bind every supplied raw HTTP200 payload to an exact original service lock.

    The caller freezes the index hash independently. An empty/subset snapshot
    never authorizes other components. Body paths and identities are exact.
    """
    index_path = Path(index_path)
    if index_path.is_symlink() or sha(index_path) != expected_index_sha256:
        raise ValueError('metadata response index drift')
    records = json.loads(index_path.read_text())
    if not isinstance(records, list) or not records:
        raise ValueError('empty metadata snapshot')
    records = _unique(records, lambda r: r['component'])
    result = {}
    for name, response in records.items():
        locked = old_lock['dependencies'].get(name)
        if not locked or locked.get('source', {}).get('type') != 'service':
            raise ValueError('metadata component not an original service lock: ' + name)
        relative = Path('followed') / (name.replace('/', '__') + '.body')
        path = index_path.parent / relative
        if (response.get('file') != relative.as_posix() or path.is_symlink()
                or not path.resolve().is_relative_to(index_path.parent.resolve())
                or response.get('http_status') != 200 or response.get('error')
                or response.get('target') or response.get('version') != locked['version']):
            raise ValueError('unverified terminal metadata: ' + name)
        expected_url = 'https://components-file.espressif.com.cn/components/' + name + '.json'
        if response.get('url') != expected_url:
            raise ValueError('metadata URL outside reviewed exact endpoint')
        if path.stat().st_size != response['bytes'] or not 0 < path.stat().st_size <= 8 * 1024 * 1024:
            raise ValueError('metadata body size drift')
        if sha(path) != response['sha256']:
            raise ValueError('metadata body hash drift')
        payload = json.loads(path.read_bytes())
        if payload['namespace'] + '/' + payload['name'] != name:
            raise ValueError('metadata component identity mismatch')
        versions = [v for v in payload['versions'] if v['version'] == locked['version']]
        if len(versions) != 1 or versions[0]['component_hash'] != locked['component_hash']:
            raise ValueError('metadata version or original component hash mismatch')
        dependencies = []
        for raw in versions[0]['dependencies']:
            # These are the exact two official source types observed in237.
            if raw.get('source') not in ('idf', 'service'):
                raise ValueError('unreviewed API dependency source')
            if raw['source'] == 'idf':
                if raw.get('name') is not None or raw.get('namespace') is not None:
                    raise ValueError('ambiguous special idf identity')
            elif raw.get('registry_url') != 'https://components.espressif.com':
                raise ValueError('unreviewed dependency registry')
            req = ComponentRequirement.from_dependency_response(DependencyResponse.model_validate(raw))
            dependencies.append(dict(**_shape(req), require=req.require, source=raw['source']))
        result[name] = dict(version=locked['version'], component_hash=locked['component_hash'],
                            body_sha256=response['sha256'], index_sha256=expected_index_sha256,
                            dependencies=_unique(dependencies, lambda d: d['name']))
    return result


def bind_api_manifest(original, contract):
    """Return a new manifest, changing visibility only after full shape equality.

    Preserve every original selector/condition/version/other manifest field.
    Never infer a private edge just because a component appears in a list.
    """
    result = copy.deepcopy(original)
    if not isinstance(result, dict) or result.get('overrides'):
        raise ValueError('unsupported manifest/global override')
    raw = result.get('dependencies', {})
    if not isinstance(raw, dict):
        raise ValueError('dependencies must be a mapping')
    by_name = _unique(raw, canonical)
    if set(by_name) != set(contract['dependencies']):
        raise ValueError('API/manifest dependency inventory differs')
    for identity, name in by_name.items():
        value = raw[name]
        if isinstance(value, str):
            value = {'version': value}
        elif isinstance(value, dict):
            value = dict(value)
        else:
            raise ValueError('unsupported manifest dependency')
        if any(value.get(k) for k in ('git', 'path', 'override_path')):
            raise ValueError('API contract cannot rebind local/git declarations')
        if value.get('registry_url', value.get('service_url', 'https://components.espressif.com')) != 'https://components.espressif.com':
            raise ValueError('manifest registry differs')
        if 'public' in value and 'require' in value:
            raise ValueError('ambiguous manifest visibility')
        req = ComponentRequirement(name=name, **value)
        expected = contract['dependencies'][identity]
        if _shape(req) != {k: expected[k] for k in ('name', 'version', 'rules', 'matches')}:
            raise ValueError('API/manifest constraint or condition differs: ' + name)
        if expected['require'] not in ('public', 'private', 'no'):
            raise ValueError('unknown API visibility')
        value.pop('public', None)
        value['require'] = expected['require']
        raw[name] = value
    return result


def verified_target(name, directory, allowed_root, expected_files, provenance):
    """Prove a target by full inventory, containment and original provenance."""
    directory, allowed_root = Path(directory), Path(allowed_root)
    if canonical(name) != name or name == 'idf' or directory.is_symlink():
        raise ValueError('invalid frozen target identity')
    if not directory.resolve().is_relative_to(allowed_root.resolve()):
        raise ValueError('frozen target escapes allowed tree')
    if (not provenance.get('component_hash') or not provenance.get('version')
            or provenance.get('source', {}).get('type') not in ('service', 'git')):
        raise ValueError('missing original frozen provenance')
    if not expected_files or inventory(directory) != expected_files:
        raise ValueError('frozen target content differs')
    return dict(name=name, path=str(directory.resolve()), files=copy.deepcopy(expected_files),
                provenance=copy.deepcopy(provenance))


def review_alias_groups(entries):
    """Diagnostic identity review only: never coalesce a lock or accept a graph."""
    groups = {}
    for alias, target in entries.items():
        identity = canonical(alias)
        if identity != target['name']:
            raise ValueError('alias canonical identity mismatch')
        if identity in groups:
            previous = groups[identity]['target']
            a, b = Path(previous['path']), Path(target['path'])
            if (a.resolve() != b.resolve() or not a.samefile(b)
                    or previous['files'] != target['files'] or previous['provenance'] != target['provenance']):
                raise ValueError('alias path/content/provenance conflict')
            groups[identity]['aliases'].append(alias)
        else:
            groups[identity] = dict(target=copy.deepcopy(target), aliases=[alias])
    return groups


def qualify_frozen_names(original, targets):
    """Qualify ONLY a proven original registry/git target before local solving.

    Existing local source selectors must point to that exact reviewed target;
    constraints, flags and conditions stay byte-value identical. No merging
    of two declarations, even when their target is the same, is allowed.
    """
    result = copy.deepcopy(original)
    deps = result.get('dependencies', {})
    changed = {}
    for name, value in deps.items():
        identity = canonical(name)
        target = targets.get(identity)
        new_name = name
        if target is not None:
            path = Path(target['path'])
            if inventory(path) != target['files'] or target['name'] != identity:
                raise ValueError('qualified target proof drift')
            if isinstance(value, dict) and any(value.get(k) for k in ('path', 'override_path', 'git')):
                raise ValueError('qualify original service/git declarations before source rewriting')
            new_name = identity
        if new_name in changed:
            raise ValueError('duplicate qualified declaration; never merge edges')
        changed[new_name] = copy.deepcopy(value)
    if 'dependencies' in result:
        result['dependencies'] = changed
    return result
