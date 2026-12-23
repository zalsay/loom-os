"""Compile a fixed read-only NAND SYSTEM bundle, not an installer."""
from hashlib import sha256
import json
from pathlib import Path
import re

CAND = Path(__file__).resolve().parent
PROVIDER = "components/loom_system_assets/"
SOURCE = PROVIDER + "loom_system_assets.c"
HEADER = PROVIDER + "loom_system_assets.h"
GENERATED = PROVIDER + "loom_system_assets_generated.h"
PLATFORM = "main/loom_platform_display.c"
NAND_PREFIX = "/nand/loom-os/system-bundles/"


def sha(raw):
    return sha256(raw).hexdigest()


def rep(body, anchor, after):
    if body.count(anchor) != 1:
        raise ValueError("source anchor drift")
    return body.replace(anchor, after, 1)


def pack(files):
    if len(files) != 74 or any(not re.fullmatch(r"(?:[a-z0-9_]+/)*[a-z0-9_]+\.lua", name) for name in files):
        raise ValueError("SYSTEM asset contract changed")
    blob = b"".join(files.values())
    if not 0 < len(blob) <= 512*1024:
        raise ValueError("required SYSTEM length outside fixed budget")
    full = sha(blob)
    path = NAND_PREFIX + "system-" + full + ".bin"
    offset = 0
    full_hash = ", ".join(f"0x{v:02x}" for v in bytes.fromhex(full))
    header = [
        "/* Generated fixed immutable SYSTEM table; payload external and verified. */",
        "#pragma once",
        f"#define LOOM_SYSTEM_ASSET_COUNT {len(files)}U",
        f"#define LOOM_SYSTEM_NAND_BYTES {len(blob)}U",
        f'#define LOOM_SYSTEM_EXPECTED_NAND_PATH "{path}"',
        f"static const unsigned char loom_system_nand_sha256[32] = {{{full_hash}}};",
        "static const loom_system_asset_record_t loom_system_asset_records[] = {",
    ]
    for name, body in files.items():
        if not body or len("/system/" + name)>191 or len(body)>65536:
            raise ValueError("invalid fixed asset size or path")
        fingerprint = ", ".join(f"0x{v:02x}" for v in sha256(body).digest())
        header.append('    {"%s", %dU, %dU, {%s}},' % (name, offset, len(body), fingerprint))
        offset += len(body)
    if offset != len(blob):
        raise ValueError("resource table bounds mismatch")
    return blob, path, ("\n".join([*header, "};", ""])).encode("ascii")


def patch_platform(raw):
    c = raw.decode("utf-8")
    c = rep(c, '#include "loom_system_assets.h"',
            '#include "loom_system_assets.h"\n'
            '/* The overlay owns this provider; the pinned system header predates it. */\n'
            'extern loom_system_result_t loom_system_prepare(void);')
    c = rep(c, "    /* Verify a fixed read through the embedded provider before mounting VFS. */",
        '''    /* NAND availability does not imply that the exact SYSTEM release is present. */
    if (loom_system_prepare() != LOOM_SYSTEM_OK) {
        loom_diag_note_esp(failure, LOOM_PHASE_SYSTEM_VFS, ESP_ERR_INVALID_STATE);
        ESP_LOGE(TAG, "Pinned NAND SYSTEM bundle unavailable before VFS mount; no installation confirmation");
        return LOOM_FAILED;
    }

    /* Verify a fixed read through the authenticated provider before mounting VFS. */''')
    c = rep(c, '        ESP_LOGW(TAG, "Fixed SYSTEM resource not readable: %d", (int)result);',
        '''        loom_diag_note_esp(failure, LOOM_PHASE_SYSTEM_VFS, ESP_ERR_INVALID_STATE);
        ESP_LOGE(TAG, "Fixed SYSTEM resource not readable: %d", (int)result);
        return LOOM_FAILED;''')
    return c.encode("utf-8")


def apply(changes, work, platform=True):
    stage = work / "stage"
    rec = json.loads((work / "generated/loom_system_assets_generated.json").read_text())["files"]
    files = {}
    for name, row in rec.items():
        path = stage / name
        if not path.is_file() or path.is_symlink():
            raise ValueError("expected regular pinned host asset")
        raw = path.read_bytes()
        if row != {"bytes": len(raw), "sha256": sha(raw)}:
            raise ValueError("host asset changed")
        files[name] = raw
    blob, path, header = pack(files)
    source = changes[SOURCE].decode("ascii")
    source = rep(source, "#include <string.h>", "#include <string.h>\n#include <stdint.h>")
    source = rep(source, "    const unsigned char *data;\n    size_t size;", "    size_t offset;\n    size_t size;")
    source = rep(source, '#include "loom_system_assets_generated.h"',
                 '#include "loom_system_assets_generated.h"\n#include "loom_572_nand_read.inc"')
    source = rep(source, '''        unsigned char digest[32];
        if (!loom_system_sha256(entry->data, entry->size, digest))''',
                 '''        if (entry->offset >= LOOM_SYSTEM_NAND_BYTES ||
            entry->size > LOOM_SYSTEM_NAND_BYTES - entry->offset)
            return LOOM_SYSTEM_INTEGRITY_ERROR;
        const unsigned char *system = loom_572_system_bytes();
        if (!system) return LOOM_SYSTEM_UNAVAILABLE;
        const unsigned char *bytes = system + entry->offset;
        unsigned char digest[32];
        if (!loom_system_sha256(bytes, entry->size, digest))''')
    changes[SOURCE] = rep(source, ".data = entry->data,", ".data = bytes,").encode("ascii")
    h = changes[HEADER].decode("ascii")
    h = rep(h, "    LOOM_SYSTEM_HASH_ERROR,", "    LOOM_SYSTEM_HASH_ERROR,\n    LOOM_SYSTEM_UNAVAILABLE,")
    h = rep(h, ''' * Success returns immutable image bytes, not a C string or a VFS handle.
 * This API has no writes, mounts, allocations, or DATA fallback of its own. */''',
               ''' * Success returns a fixed immutable PSRAM view, not a C string or VFS handle.
 * No runtime writes, path fallback, mounts, or allocations during reads. */''')
    h = rep(h, "/* Read-only metadata used", """/* Called once from the board owner after the normal DATA mount and before
 * mounting SYSTEM. Reads exactly one fixed versioned NAND file. */
loom_system_result_t loom_system_prepare(void);

/* Read-only metadata used""")
    changes[HEADER] = h.encode("ascii")
    changes[GENERATED] = header
    changes[PROVIDER + "loom_572_nand_read.inc"] = (CAND / "loom_572_nand_read.inc").read_bytes()
    if platform:
        changes[PLATFORM] = patch_platform(changes[PLATFORM])

    directory = work / "external-system"
    directory.mkdir(mode=0o700)
    name = Path(path).name
    (directory / name).write_bytes(blob)
    (directory / "BUNDLE.json").write_text(json.dumps(dict(
        intended_read_only_nand_path=path, bytes=len(blob), sha256=sha(blob), file=name, asset_count=len(files),
        staged_on_device=False, overwrites_previous_bundle=False, scoped_to_exact_build=True,
    ), indent=2)+"\n")
    return len(blob)
