"""Stage and verify a fixed Loom SYSTEM candidate without executing any Lua."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil

import display_closure as closure

ROOT = closure.ROOT
ASSET_DIR = "runtime-assets"
MANIFEST = "SYSTEM-ASSETS.json"
# Local working-tree bytes, selected from provision/runtime_files.lua plus the
# legacy bootstrap. The list is reviewed explicitly, not evaluated at build time.
PINS = (
    ('api/agent.lua', 793, '9e5604ae690a0921b4090dae5420dc187d72982a638fc3394413d556db7f8aca'),
    ('api/creator.lua', 1060, '9b93439e201131f858316af1bcc16a525f494a868a07b5800e37457a41b13244'),
    ('api/gpio.lua', 4338, '3cf96ed5f7b8b5e87d8954f3c09032c22a05749317c18380fc2b75fe24954a5f'),
    ('api/nav.lua', 686, 'c518a6ddcf00566c043bb8dd7e8b06305e9d69765381f7f5ef22722f0402552e'),
    ('api/network.lua', 1259, '59d157cdff1007e4c6bbe9bb6ce8f5278bd38dd3bd0e3c4f732503d752192f6f'),
    ('api/notify.lua', 1108, '74a85446b84c7551a16705416ac1fa11bf16b54b21955ca8e863cf09ace1a09c'),
    ('api/sensor.lua', 976, '4e633ba42eee3c5285d7f5edd0f84964c700490c50fd1e8e4fdb319ba2772091'),
    ('api/service.lua', 346, '42e2e6bdc56ed1842a364f1de8d060b948a49dd9692aab40e12f3e702243941e'),
    ('api/storage.lua', 4918, 'c4c522783017243c585b4908be656b6d1a550fc4d9fa8a6a86575be06bdd1fcf'),
    ('api/store.lua', 1073, '31f7fd8c72dff62c7e4024d975ce5c528f5520a18f4aa1ff297ca7ebd6732f3c'),
    ('api/system.lua', 2308, '99c6a968f464d70e4d5c3779721001535735c3ebd602f7faf4d09dc1892e0bbd'),
    ('api/timer.lua', 1682, '352f684c112b17b6a2e98218d2593e1347f648007b913661c13a3cb81558644e'),
    ('api/ui.lua', 11917, 'e6b4ac446957f9600793f8f7a6fce2aa7f812e19470cbba7ba6d293941ee6944'),
    ('boards/mosaico.lua', 4900, 'ffb82f14eb9b98ca8b284f8020cd8e4a9a50117f38d0add78eb293216988be97'),
    ('bootstrap.lua', 4441, 'ea5ac8916567f800474bc485e1127f9023b21790f10754855081843d26d86e65'),
    ('core/app_author.lua', 6177, '90a879699d05f1a334d1b68a80069f251f698a28ea4e26531cd7ddd6bb117a01'),
    ('core/app_backend.lua', 6801, '0f2fbdac4d1cef4cd5c2d35c1ae13f3e485e4ebb31dc04a24acecdd92c6e5237'),
    ('core/app_installer.lua', 3918, '3609e661522c5c811d08e91f1cd09154a5500969bc3613b3770d3521b9d97800'),
    ('core/app_runtime.lua', 8049, '884ec3d66273e427202b247f9d91c407b34c9fb0401cc33c65bcdef564395237'),
    ('core/app_update.lua', 4511, '6812b25e434ec4f56a2a9f7dbd3c587c203a3b8480a48ee427bb4816c57913b4'),
    ('core/app_validator.lua', 3208, '82201e3d210ae1467f9d401e1a51da387850a16db7c866c4f124afb3f3f16b9b'),
    ('core/apps.lua', 9621, '94f6094be478d8a6052a10a218fe049e9ddc9de306d1ba9e8527e319fc34d627'),
    ('core/author_workspace.lua', 3247, '5639079244ce8e09f1b3146b215ebad06e57a43adffecb38a900617360fa2263'),
    ('core/autostart.lua', 4955, '9374c9f73bc3f810ad12d3f520b4fde83151f4fe90ccc3366684dcd3e4d856a9'),
    ('core/board.lua', 2311, '9b27f3fe21781c75e5cde59cb7616343ea9b9e3180ca9c7f4e8cc642798311a6'),
    ('core/capability_catalog.lua', 1020, 'e51a96b7e1ef12b7313665d038e9ce129d9786618ccf5fd1dfea04e3c5ac583d'),
    ('core/context.lua', 2437, '2e1e2769847aef6a6df8bd9b330133b72adc340a52960699b884d089eb870782'),
    ('core/control_modules.lua', 11984, 'e1ede9ef089a61e456fcf980c9282f37b799aaacb41f3010208ece7eae9bee59'),
    ('core/control_pairing.lua', 15490, '8818a63a834dc6b393c30cc94e84e5a5d3c16bc68cf19ca3f7f7196737821d2a'),
    ('core/creator_runtime.lua', 1778, '743c045e07651c617a9dbc1c48793700735a5c25438eb78f73ab2eca4ef83247'),
    ('core/errors.lua', 1843, 'eba9a85baa482c7421dc68a128ffebf16d4a44c4ccbae0731f52be8c314ccc31'),
    ('core/http_control.lua', 18761, '457e8459cd0e5dd7886093fb48067731a03099d005ffd6a8d78d31e5bb7f4f3d'),
    ('core/manifest.lua', 10062, '4dfef8d6492a2e24303c365ee6dd626846e8f0d60b71b7b98f911a8e83217577'),
    ('core/navigation.lua', 1611, '9193e9c9281f37f88403e30664e271b5817516a4e14a0c2269eabd7fb386f7ae'),
    ('core/notifications.lua', 1628, '0e5f78d33ac9d12cbe073859cc36b76c493e5dbb43457e4ef01c5c2409029c6b'),
    ('core/paths.lua', 2713, '1f682be48761825e8eb6d634977a5ca2ddfae5cc53da3d5b0dd9c152173e8314'),
    ('core/permissions.lua', 2745, 'bd44c32a7c26d4e1c8063842a2512a5c8690de43e83c795d7b719f83014c5035'),
    ('core/remote_debug.lua', 4459, '3d283473f4e1a527b5cdcd40658a0848b47bba0f0dcc27d348407b88529c2676'),
    ('core/resources.lua', 4919, '46e1b1087f4c08c287ce5a26748cffb46416103d3b93c39c66641e3404e794e8'),
    ('core/runtime_control.lua', 696, 'ece962faa9486440e01e2bca34f5a7f6b57a1eca646c14b07a4c4ae74445ea58'),
    ('core/runtime_update.lua', 12306, 'bcdcfffc4491150547593017f448b153f82f93932abd5b25e7cbeef7fed75e6f'),
    ('core/runtime_version.lua', 5087, 'b6b3048e3feaafb634a13509d957c48a1e9c497c9d844ee1661ba85e0bd2923c'),
    ('core/sandbox.lua', 6377, '4a81304a0e01896bf117d31e216bc4752474586bd6b2a7ddd5077dd9352ee71a'),
    ('core/sensors.lua', 1981, '74a6cb00262ea62893abb30143f2903e3d1cebc7ba94e884a1b8133fe52d75c0'),
    ('core/service_runner.lua', 4841, '99ce0d96c7266af2748f24f456fa54ab9f98d39193bca473c18f673c90262ef5'),
    ('core/settings.lua', 6375, 'd7a80bdf7d427b81402b1ca7c61038ba868a39789ee0030b929e200a1677dde4'),
    ('core/timers.lua', 4048, '5aad283ae17b17701a2be7229523fd2e534416b2b8020b055e57874f6a730586'),
    ('core/ui_runtime.lua', 11368, '6d99a424f427692a68a1d3d65e63169c7f354913fcd96fb4a6e40cbd7944b61a'),
    ('core/update_async.lua', 8139, 'd6eeb3a3764545299682f3474c08517281c9e54b4f78b97ff503f60d1313e5c3'),
    ('core/version.lua', 172, '19a8b0899df3f9c9f23fa2cfcc3e878c366360469d64c71dd79e8cfeeba644c4'),
    ('main.lua', 10185, 'b67b0bd2e22567f7bcdfcdf72954c761e0ad23d44f0b5439074055b8ba5741ee'),
    ('system/agent/app_builder.lua', 986, '5cf9cc89ee0adacbf3d03de6376784cab06d6b67a7cacfba956dd2de7f023753'),
    ('system/agent/runtime.lua', 1453, 'd7756ca5a4a61bbd2f244c24f991e815c65d77496aa6b07fa04b3e39ffc13ad5'),
    ('system/async/espclaw_jobs.lua', 4209, '69e1c763cbba1514588c6a992529498391e30d6fa6e142e716e427034e30c682'),
    ('system/http/control_worker.lua', 10793, '47c6ea1c767b6f9bd98d00d4e7ead93933601a8ab681fecfbe1743ee83055099'),
    ('system/net/adapters/espclaw_http.lua', 3673, '2021ccdc3fc8a299e76b9acb24bea9bc58556f40e8ea836e47fce7c06f6a1c84'),
    ('system/net/adapters/espclaw_websocket.lua', 723, '818f837cf4bf3820cc861ef8ed1cd1d4e0727a5124cff935df1c576e4180e44f'),
    ('system/net/download.lua', 2705, 'e33812bfa9f3c8b1253748396745b4872ea38002ad812c13f4bcd41b7e3c193e'),
    ('system/net/errors.lua', 1097, '1bed08adfe0e871c5b5e7905017770a6f6ca67fb17eaf12c5289146980539605'),
    ('system/net/http_client.lua', 5506, 'f393293a920123c221a233b3f3cddc1c83fb17359f7bc89ad9c8e25336ed4780'),
    ('system/net/request.lua', 1689, '32f5d0ad0c2be569174400cb185f54852bce7d2c5dbe29f3ed6c951b2adb5935'),
    ('system/net/websocket_client.lua', 5070, '3900b4f3df128c894bdf728508b7756f62dc5fea6a558956acb9560623d22e48'),
    ('system/settings_status.lua', 658, '389d69c234da927d625926ff7b1b053a9d5d6067b73e3073843851432532e265'),
    ('ui/crash_screen.lua', 953, 'bf3a6bcafd57fad1389caa160b247b2145223beeb7e4d7e79f9ce9c270fa33b2'),
    ('ui/launcher.lua', 6914, '80871cdf7c4eb5fc271f33dc11e12a8c720dc2d1e7a808867a2cdb1249e97cfd'),
    ('ui/notification_center.lua', 1424, '9571e4b14e5c00dfe23856d4ea02d339cc6b8c21882600d81dd52d3cfedc0777'),
    ('ui/settings.lua', 11991, '33ecc5f445ea4d27d555486ab963ec838e32a561d0bfc5333a6a5bfef23a9e22'),
    ('update/async_install_worker.lua', 2698, 'e6f338fa27b191a1a31ebb68440511bef3648d55ec6dd9aa74244fea6f71ea28'),
    ('update/release_client.lua', 4628, 'c7c7c576e70209209ef568aa75a3e06b9fc44d8b82464b0d8f190e27eb8a2a25'),
    ('update/runtime_backend.lua', 189, '4752a6dd1357849d43a02ad6724f1f4347598813c9aeb41770ec8cc535f470a8'),
)


def fingerprints():
    files = {}
    for name, size, sha256 in PINS:
        closure.relative(name)
        if (not re.fullmatch(r"(?:[a-z0-9_]+/)*[a-z0-9_]+\.lua", name) or name in files
                or type(size) is not int or size <= 0
                or not re.fullmatch(r"[0-9a-f]{64}", sha256)):
            raise ValueError("Invalid or duplicate SYSTEM asset pin: " + name)
        files[name] = dict(bytes=size, sha256=sha256)
    if not {"bootstrap.lua", "main.lua", "ui/launcher.lua"} <= files.keys():
        raise ValueError("Required SYSTEM asset pins missing")
    return dict(sorted(files.items()))


def describe(files):
    summary = closure.tree_summary(files)
    return dict(schema=1, snapshot="loom-runtime-working-tree-candidate",
                pin_sha256=summary["sha256"], source_bytes=summary["bytes"],
                files=files, embedded=False, mounted=False, lua_executed=False)


def manifest_bytes(binding):
    return (json.dumps(binding, sort_keys=True, indent=2) + "\n").encode("utf-8")


def _check(path, expected, changed):
    try:
        actual = closure.regular(path)
    except FileNotFoundError as error:
        raise ValueError("Missing SYSTEM asset: " + str(path)) from error
    if actual != expected:
        raise ValueError(changed + str(path))


def collect(root=ROOT):
    root = Path(root).absolute()
    if root != root.resolve() or not root.is_dir():
        raise ValueError("Canonical SYSTEM source root required")
    files = fingerprints()
    for name, expected in files.items():
        _check(root / name, expected, "Pinned SYSTEM asset mismatch: ")
    return describe(files)


def copy_to(destination, source_root, binding):
    destination = Path(destination).absolute()
    source_root = Path(source_root).absolute()
    if destination != destination.resolve() or destination.exists():
        raise FileExistsError("New canonical SYSTEM asset directory required")
    if collect(source_root) != binding:
        raise ValueError("SYSTEM asset preparation binding changed")
    destination.mkdir(mode=0o700)
    for name, expected in binding["files"].items():
        source, target = source_root / name, destination / name
        _check(source, expected, "Pinned SYSTEM asset mismatch before copy: ")
        target.parent.mkdir(parents=True, exist_ok=True)
        with source.open("rb") as src, target.open("xb") as dst:
            shutil.copyfileobj(src, dst)
    with (destination / MANIFEST).open("xb") as stream:
        stream.write(manifest_bytes(binding))
    verified = validate_stage(destination, source_root)
    if verified != binding:
        raise ValueError("SYSTEM asset readback binding changed")
    return verified


def validate_stage(stage, source_root=ROOT):
    # Bind the staged files to the independent, reviewed pins, not the staged
    # manifest or PREPARED.json; those cannot authorize changed or extra files.
    stage = Path(stage).absolute()
    binding = collect(source_root)
    body = manifest_bytes(binding)
    expected = {**binding["files"], MANIFEST: dict(
        bytes=len(body), sha256=hashlib.sha256(body).hexdigest())}
    actual = closure.inspect_tree(stage)
    if actual.keys() != expected.keys():
        raise ValueError("SYSTEM asset file set changed (missing or extra files)")
    for name, fingerprint in expected.items():
        if actual[name] != fingerprint:
            raise ValueError("Staged SYSTEM asset changed: " + name)
    return binding


def _header_for_stage(stage, binding):
    rows = []
    for index, (name, expected) in enumerate(binding['files'].items()):
        data = (Path(stage) / name).read_bytes()
        if len(data) != expected['bytes'] or hashlib.sha256(data).hexdigest() != expected['sha256']:
            raise ValueError('Embedded SYSTEM source changed: ' + name)
        values = []
        for offset in range(0, len(data), 16):
            values.append('    ' + ', '.join('0x%02x' % byte for byte in data[offset:offset + 16]) + ',')
        rows.extend([
            'static const unsigned char loom_system_asset_data_%d[] = {' % index,
            *values,
            '};',
        ])
    rows.extend([
        'static const loom_system_asset_record_t loom_system_asset_records[] = {',
    ])
    for index, (name, expected) in enumerate(binding['files'].items()):
        digest = ', '.join('0x%02x' % byte for byte in bytes.fromhex(expected['sha256']))
        rows.append('    {"%s", loom_system_asset_data_%d, sizeof(loom_system_asset_data_%d), {%s}},' %
                    (name, index, index, digest))
    rows.append('};')
    prefix = [
        '/* Generated by pack_runtime.py; fixed read-only SYSTEM snapshot. */',
        '#pragma once',
        '#define LOOM_SYSTEM_ASSET_COUNT %dU' % len(binding['files']),
    ]
    return ('\n'.join(prefix + rows) + '\n').encode('ascii')


def generate_embedded(stage, output_dir):
    """Generate C constants from a validated stage; no link or execution here."""
    stage = Path(stage).absolute()
    output_dir = Path(output_dir).absolute()
    binding = validate_stage(stage)
    if (binding['source_bytes'] > 512 * 1024 or
            any(len('/system/' + name) > 191 or fp['bytes'] > 64 * 1024
                for name, fp in binding['files'].items())):
        raise ValueError('Fixed SYSTEM embedding limits exceeded')
    header = _header_for_stage(stage, binding)
    report = dict(schema=1, snapshot=binding['snapshot'], pin_sha256=binding['pin_sha256'],
                  source_bytes=binding['source_bytes'], files=binding['files'],
                  generated_for_embedding=True, mounted=False, lua_executed=False,
                  header_sha256=hashlib.sha256(header).hexdigest(),
                  header_bytes=len(header), device_requests=0)
    if output_dir != output_dir.resolve():
        raise ValueError('Canonical embedded output directory required')
    output_dir.mkdir(parents=True, exist_ok=True)
    outputs = {
        'loom_system_assets_generated.h': header,
        'loom_system_assets_generated.json': (json.dumps(report, sort_keys=True, indent=2) + '\n').encode(),
    }
    for name, body in outputs.items():
        target = output_dir / name
        if target.exists() or target.is_symlink():
            if target.is_symlink() or not target.is_file() or target.read_bytes() != body:
                raise FileExistsError('Refusing changed generated SYSTEM asset: ' + name)
    for name, body in outputs.items():
        target = output_dir / name
        if not target.exists():
            with target.open('xb') as stream:
                stream.write(body)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--check-stage", type=Path)
    actions.add_argument("--generate-embedded", type=Path)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    try:
        if args.check_stage is not None:
            if args.output_dir is not None:
                parser.error('--output-dir is only for --generate-embedded')
            binding = validate_stage(args.check_stage)
        else:
            if args.output_dir is None:
                parser.error('--output-dir is required with --generate-embedded')
            report = generate_embedded(args.generate_embedded, args.output_dir)
    except (ValueError, OSError) as error:
        parser.exit(1, "Loom SYSTEM asset check failed: " + str(error) + "\n")
    if args.check_stage is not None:
        print(f'Loom SYSTEM assets verified: {len(binding["files"])} files, '
              f'{binding["source_bytes"]} bytes (staged only)')
    else:
        print(f'Loom SYSTEM assets generated: {len(report["files"])} files, '
              f'{report["source_bytes"]} bytes; link not verified here')


if __name__ == "__main__":
    main()
