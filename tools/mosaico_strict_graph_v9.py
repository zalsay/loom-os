"""Five snapshot-proven short names, without widening V8 alias merge policy.

Only an in-memory spelling view changes. V8 still compares versions, targets,
conditions, direct roots and every lock/CMake edge. No solver or writes.
"""
import copy
import json
import os
from pathlib import Path
import stat

import yaml
from tools import mosaico_strict_graph_v8 as previous

PROVEN = {
    'cmake_utilities': ('0.5.3', '8c21ccd7648224f955d0f8e694fca3e5c469db87ceea389ebbf66b6e5c5da239'),
    'esp_cam_sensor': ('2.4.0', '8152f7b4ef018d89bf18fda8ba424ed15ce7495ee29d4bf3a5f0e656a5b840de'),
    'esp_sccb_intf': ('1.0.0', 'cacf0e725f70255ec64638b3e65fb4924d06f558e11c858013945cafc581dcd6'),
    'usb': ('1.6.0', 'da59208eee4b3f5e0c666dddd589a3fced771bcbfc1da1b59366b7735298b597'),
    'usb_host_uvc': ('2.5.2', 'e1d682434db5632a15448649c256a3fbe941a1a21b04737b9bf12cd0d99246d5'),
}
SNAPSHOT = {
    'lock': 'eb90e637b1b9802f6056b29454a52bd8b5a7678e884781a44877a5330df119ea',
    'description': '09bcda722505559bfed2baaa6620be04fba4787f3225cef29c7ae0c2e9b09359',
    'after': '78300e4573d6d5f9012574668ab6313edcde7f5879f0447094e4961ed5144a2e',
    'parent': '160f6f3fcd1b6f86001377cc966ed4c6b6bd63c8e9c652e42515acf315900f1e',
}


def regular(path, root):
    path = previous.checked_path(path, root)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError('proof input must be unshared regular file')
    return path


def source_inventory(path, root):
    path = previous.checked_path(path, root)
    if not path.is_dir():
        raise ValueError('proof source is not directory')
    def walk_error(error):
        raise error
    for folder, dirs, files in os.walk(path, followlinks=False, onerror=walk_error):
        for name in dirs + files:
            item = Path(folder)/name
            info = item.lstat()
            if stat.S_ISLNK(info.st_mode):
                raise ValueError('proof source contains link')
            if not stat.S_ISDIR(info.st_mode):
                regular(item, root)
    return previous.inventory(path)


def prove_aliases(contract, candidate, description, manifest_pins):
    """Pure fixture-capable proof; production pins are fixed by compare_snapshot."""
    if set(manifest_pins) != set(PROVEN):
        raise ValueError('proof must cover exactly five reviewed names')
    root = previous.checked_path(contract['new_root'], contract['new_root'])
    references = contract['references']
    proofs = []
    for raw, (version, _) in PROVEN.items():
        canonical = 'espressif/' + raw
        relative = 'vendor/loom_frozen_components/espressif__' + raw
        if (canonical not in references or raw in references
                or canonical in contract['aliases'] or canonical in candidate['dependencies']):
            raise ValueError('proof identity collision or already reviewed alias')
        ref = references[canonical]
        expected = previous.checked_path(root/relative, root)
        if previous.checked_path(ref['after'], root) != expected:
            raise ValueError('proof reference path differs')
        matches = [name for name, row in references.items()
                   if previous.checked_path(row['after'], root) == expected]
        if matches != [canonical]:
            raise ValueError('proof source identity not unique')
        node = candidate['dependencies'].get(raw)
        if not isinstance(node, dict) or node.get('source') != dict(type='local', path=relative):
            raise ValueError('proof requires exact local short-name source')
        if (node.get('version') != version or ref['provenance'].get('version') != version
                or contract['expected_nodes'][canonical]['version'] != version):
            raise ValueError('proof version differs')
        for side, source_root in (('before', contract['old_root']), ('after', root)):
            if source_inventory(ref[side], source_root) != ref['files_'+side]:
                raise ValueError('proof complete source differs: '+canonical+' '+side)
        manifest = regular(expected/'idf_component.yml', root)
        digest = previous.sha(manifest)
        if (digest != manifest_pins[raw]
                or digest != ref['files_after'].get('idf_component.yml')
                or str(yaml.safe_load(manifest.read_text()).get('version')) != version):
            raise ValueError('proof manifest digest/version differs')
        key = canonical.replace('/', '__')
        info = description['build_component_info'].get(key)
        if (not isinstance(info, dict)
                or previous.checked_path(info['dir'], root) != expected
                or info.get('alias') != 'idf::'+key or info.get('target') != '___idf_'+key):
            raise ValueError('proof effective CMake identity/source differs')
        hits = [name for name, row in description['build_component_info'].items()
                if Path(row['dir']).resolve() == expected]
        if hits != [key]:
            raise ValueError('proof effective CMake source not unique')
        proofs.append(dict(raw=raw, identity=canonical, path=str(expected), version=version,
            manifest_sha256=digest, files_before=ref['files_before'], files_after=ref['files_after'],
            provenance=ref['provenance'], cmake_name=key))
    return proofs


def spelling_view(candidate, proofs):
    """Rename only proved lock keys/direct spellings, never merge lock nodes."""
    pairs = {p['raw']: p['identity'] for p in proofs}
    if len(proofs) != 5 or pairs != {raw:'espressif/'+raw for raw in PROVEN}:
        raise ValueError('incomplete/duplicate/nonreviewed proof identity')
    if any(raw not in candidate['dependencies'] or target in candidate['dependencies']
           for raw, target in pairs.items()):
        raise ValueError('short/canonical node collision or missing source')
    view = copy.deepcopy(candidate)
    view['dependencies'] = {pairs.get(name, name): node for name, node in view['dependencies'].items()}
    direct = view['direct_dependencies']
    if len(direct) != len(set(direct)):
        raise ValueError('duplicate direct dependency')
    view['direct_dependencies'] = [pairs.get(name, name) for name in direct]
    return view


def differences(contract, candidate, description, manifest_pins):
    proofs = prove_aliases(contract, candidate, description, manifest_pins)
    view = spelling_view(candidate, proofs)
    # No aliases are added to contract. In particular duplicate nodes cannot
    # gain V8's historical-alias merging permission from these new proofs.
    result = dict(lock=previous.lock_differences(contract, view),
                  cmake=previous.cmake_differences(contract, description))
    return dict(proofs=proofs, differences=result,
                strict_graph_accepted=not any(result.values()), deployment_ready=False)


def compare_snapshot(contract, paths):
    """Require the exact preserved official outputs and immutable ancestry."""
    if set(paths) != set(SNAPSHOT):
        raise ValueError('incomplete snapshot evidence')
    data = {}
    for name, expected in SNAPSHOT.items():
        path = Path(paths[name])
        regular(path, path.parent)
        if previous.sha(path) != expected:
            raise ValueError('snapshot digest differs: '+name)
        data[name] = yaml.safe_load(path.read_text()) if name == 'lock' else json.loads(path.read_text())
    root = Path(contract['new_root'])
    if (Path(paths['lock']) != root/'dependencies.lock'
            or Path(paths['description']) != root/'build/project_description.json'):
        raise ValueError('snapshot output path differs')
    from tools import mosaico_graph_relocation_v2 as relocation
    expected_view = relocation.comparison_view(data['parent'], Path(data['parent']['new_root']),
                                               root, data['after']['files'])
    if contract != expected_view:
        raise ValueError('comparison view differs from frozen parent and after snapshot')
    result = differences(contract, data['lock'], data['description'],
                         {name:row[1] for name,row in PROVEN.items()})
    for name, expected in SNAPSHOT.items():
        if previous.sha(paths[name]) != expected:
            raise ValueError('snapshot changed during comparison')
    result['snapshot_sha256'] = dict(SNAPSHOT)
    return result
