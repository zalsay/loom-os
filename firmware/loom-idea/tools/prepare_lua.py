"""Verify pinned local component bytes, then copy once to a new isolated directory.

No download, dependency install, source mutation, build or device access.
CHECKSUMS.json itself is pinned, not accepted on trust from a mutable cache.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil

PROJECT = Path(__file__).resolve().parents[1]
DESTINATION = PROJECT/'.deps/lua_5_5_0_7'
CHECKSUM_SHA256 = '5a87d74c71d0b2a28da9c2f617dfbb5dbd53ca6015e43e61b2e2d35abfa13c02'
COMPONENT_HASH = '10698fd2d729b63cca8b882e219c3fa3bd8a9adea26f814f2febb624d0385c23'

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def verify(source):
    source = Path(source).absolute()
    if source != source.resolve() or not source.is_dir():
        raise ValueError('Canonical component directory required')
    checksum = source/'CHECKSUMS.json'
    if not checksum.is_file() or checksum.is_symlink() or sha(checksum) != CHECKSUM_SHA256:
        raise ValueError('Pinned checksum manifest mismatch')
    manifest = json.loads(checksum.read_text())
    if manifest['algorithm'] != 'sha256' or manifest['version'] != '1.0':
        raise ValueError('Unexpected checksum schema')
    files = {'CHECKSUMS.json': dict(bytes=checksum.stat().st_size, sha256=sha(checksum))}
    for row in manifest['files']:
        name = row['path']; path = PurePosixPath(name)
        if path.is_absolute() or '..' in path.parts or str(path) != name or name in files:
            raise ValueError('Non-canonical or duplicate checksum path')
        file = source/name
        if not file.is_file() or file.is_symlink() or file.stat().st_size != row['size'] or sha(file) != row['hash']:
            raise ValueError('Component file mismatch: '+name)
        files[name] = dict(bytes=row['size'], sha256=row['hash'])
    actual = set()
    for file in source.rglob('*'):
        if file.is_symlink(): raise ValueError('Symlink not allowed')
        if file.is_file(): actual.add(str(file.relative_to(source)))
    if len(files) != 117 or actual != set(files):
        raise ValueError('Unexpected component file set')
    if (source/'lua/luaconf.h').exists():
        raise ValueError('Shadow configuration not allowed')
    sources = re.findall(r'"(lua/[a-z0-9]+\.c)"', (source/'CMakeLists.txt').read_text())
    if len(sources) != 32 or len(set(sources)) != 32 or 'lua/lua.c' in sources or any(n not in files for n in sources):
        raise ValueError('Unexpected official library source set')
    return dict(component='georgik/lua', version='5.5.0~7', component_hash=COMPONENT_HASH,
        checksum_sha256=CHECKSUM_SHA256, files=files, library_sources=sources,
        tree_sha256=hashlib.sha256(json.dumps(files, sort_keys=True, separators=(',',':')).encode()).hexdigest())

def prepare(source, destination=DESTINATION):
    source = Path(source).absolute(); destination = Path(destination).absolute()
    if destination != destination.resolve() or destination.exists() or destination.is_symlink():
        raise FileExistsError('New canonical destination required; no overwrite or resume')
    report = verify(source)
    destination.mkdir(mode=0o700) # A failed copy stays consumed; never delete/retry it.
    for name in report['files']:
        target = destination/name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source/name, target)
    if verify(destination) != report:
        raise ValueError('Copied dependency differs from pinned source')
    report.update(source=str(source), destination=str(destination), device_requests=0)
    return report

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    with args.report.open('x') as f:
        json.dump(prepare(args.source), f, indent=2)
    print('PINNED_LUA_COPIED_AND_READBACK_VERIFIED; 116 manifest entries; DEVICE0')

if __name__ == '__main__': main()
