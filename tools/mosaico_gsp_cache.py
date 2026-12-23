"""Select the existing signed-preparation GSPC cache without modifying SDK/source.

Historical signature verification is evidence, not a new signature check. Exact
receipt, metadata and binary digests are required before official cached/version
and component compatibility checks run in the offline configuration process.
"""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE_RELATIVE = Path('firmware/.build-cache/gsp-tools')
RECEIPT_RELATIVE = Path('copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录/2026-10-27-ep04-native-build-gspc-171/gspc-prepare.json')
VERSION = '0.9.0'
BINARY_RELATIVE = Path('gspc/v0.9.0/macos-aarch64/bin/gspc')
RECEIPT_SHA = '82d777371244d46ce18dee896f3f06433047590a797e92c15d396bab7b5e9e24'
METADATA_SHA = 'af58fa40c84f5ebe1a7b1c2248ab7777553a2514a6f56e8b5621eeb2c87eda30'
BINARY_SHA = 'd344fd013e092768d95fa30ac16730ac6071caccc49f036d8a17bc35211c009b'
MANIFEST_URL = 'https://dl.espressif.com/AE/gsp/gspc/v0.9.0/manifest.json'
ARTIFACT = dict(os='macos', arch='aarch64', archive='gspc-0.9.0-macos-universal2.tar.gz',
                signature='gspc-0.9.0-macos-universal2.tar.gz.sig', signature_encoding='raw',
                signature_algorithm='ed25519', key_id='gsp-release', archive_format='tar.gz', binary='gspc')
EXPECTED_DOWNLOADS = (
    ('manifest.json', 2121, '49b275572f25c09c6619557378866324e4ca7e19ee7d301fd0e6c920d91ca717'),
    (ARTIFACT['archive'], 8229925, '5aa28b3530299da2559c0ae32eed5b4fa91852e6e3fcaf0e01729efd1d646ac1'),
    (ARTIFACT['signature'], 64, '60f941d3872e42379a8b118fcba7fa90f3c7492939e712a9006e187c32b5eb41'),
)
AMBIENT_OVERRIDES = ('GSPC_EXECUTABLE', 'GSPC_PUBLIC_KEYS_FILE', 'GSP_TOOLS_BASE_URL',
                     'GSPC_BASE_URL', 'GSP_VERSION', 'GSPC_CACHE_DIR')


def digest(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1048576), b''):
            result.update(block)
    return result.hexdigest()


def validate_metadata(value):
    expected = dict(version=VERSION, manifest_url=MANIFEST_URL, artifact=ARTIFACT)
    if value != expected:
        raise ValueError('GSPC cache metadata differs from reviewed official artifact')


def offline_environment(base, cache):
    """A child-only environment; never bypass official executable resolution."""
    cache = Path(cache)
    if not cache.is_absolute():
        raise ValueError('GSPC cache path must be absolute')
    result = dict(base)
    for key in AMBIENT_OVERRIDES:
        result.pop(key, None)
    result.update(GSP_TOOLS_CACHE_DIR=str(cache), GSP_TOOLS_NO_AUTO_DOWNLOAD='1')
    return result


def verified_environment(base, root=ROOT):
    root = Path(root).resolve()
    cache = root / CACHE_RELATIVE
    binary = cache / BINARY_RELATIVE
    metadata = binary.parent.parent / 'metadata.json'
    receipt = root / RECEIPT_RELATIVE
    component_version = root / 'firmware/.build-cache/builds/2026-10-27-native-control-01/source/managed_components/espressif__esp-gsp/.gspc_version'
    for path in (receipt, component_version, metadata, binary):
        for segment in (path, *path.parents):
            if segment == root:
                break
            if segment.is_symlink():
                raise ValueError('GSPC input symlink rejected')
        if not path.is_file():
            raise ValueError('GSPC input missing: ' + str(path.relative_to(root)))
    expected = ((receipt, RECEIPT_SHA), (metadata, METADATA_SHA), (binary, BINARY_SHA))
    if any(digest(path) != value for path, value in expected):
        raise ValueError('GSPC input digest differs from reviewed preparation')
    if component_version.read_text().strip() != VERSION:
        raise ValueError('component GSPC version differs')
    validate_metadata(json.loads(metadata.read_text()))
    record = json.loads(receipt.read_text())
    downloads = [dict(url=MANIFEST_URL.rsplit('/', 1)[0] + '/' + leaf, bytes=size, sha256=value)
                 for leaf, size, value in EXPECTED_DOWNLOADS]
    if record.get('version') != VERSION or record.get('executable') != str(binary) or record.get('executable_sha256') != BINARY_SHA or record.get('downloads') != downloads:
        raise ValueError('GSPC preparation receipt contract differs')
    evidence = dict(version=VERSION, cache=str(cache), executable=str(binary), executable_sha256=BINARY_SHA,
                    metadata_sha256=METADATA_SHA, preparation_receipt_sha256=RECEIPT_SHA,
                    historical_signature='session171 official built-in Ed25519 verification; not reverified here',
                    automatic_download=False, direct_executable_override=False, deployment_ready=False)
    return offline_environment(base, cache), evidence
