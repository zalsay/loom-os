"""Rebuild the exact 587 single-image feature set with the 588 Lua/UI cleanup."""
import argparse
from hashlib import sha256
import importlib.util
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import zlib

from elftools.elf.elffile import ELFFile

from runtime_588 import CHANGED, edit, once, patch_files

AT = Path(__file__).resolve().parent
PREVIOUS = AT.with_name("model_no_selftest_587")
ONBOARDING = AT.with_name("local_onboarding_575")
BUDGET = AT.with_name("idea_sta_budget_571")
BASE_ELF_SHA = "ffaa7665078bb68fec3bf88fa9842dd367e4beb6d8677c76509a11a754c7e2b1"
BASE_SCRIPT_SHA = "f29e5fe8eeb1cc5ef513afb627d969507094ce7f622bf8ad45c0fd7aa2502876"
BASE_ONBOARDING_SHA = "b78d21806de4e7b531f05b9d39530fbabb965fda6ebe51e3fc180ba9b0ac8e65"
STORAGE_SOURCE_SHA = "fe6ab594e2c0faad7373639a1e08971aa9a918e62664800353134cb47bff88bc"

def exact(path, pin):
    if path.is_symlink() or not path.is_file():
        raise ValueError("regular pinned input required: " + str(path))
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != pin:
        raise ValueError("pinned input changed: " + str(path))
    return raw


def elf_resources(path):
    """Read immutable Lua and enumerate every module from the actual linked ELF."""
    with path.open("rb") as f:
        elf = ELFFile(f)
        if elf.elfclass != 32 or elf.header["e_machine"] != "EM_RISCV":
            raise ValueError("unexpected target")
        syms = elf.get_section_by_name(".symtab")
        flash = elf.get_section_by_name(".flash.rodata")
        flash_bytes = flash.data()
        def read(name):
            data = []
            for s in syms.get_symbol_by_name(name) or []:
                assert s["st_info"]["type"] == "STT_OBJECT"
                assert elf.get_section(s["st_shndx"]).name == flash.name
                off = s["st_value"] - flash["sh_addr"]
                assert 0 <= off <= len(flash_bytes) - s["st_size"]
                data.append(flash_bytes[off:off+s["st_size"]])
            return data

        compressed, = read("loom_system_deflate")
        stream = zlib.decompress(compressed, -15)
        digest, = read("loom_system_whole_sha")
        assert sha256(stream).digest() == digest
        table, = read("loom_system_asset_records")
        assert len(table) == 74 * struct.calcsize("<III32s")
        assets, end = {}, 0
        for addr, start, count, expected in struct.iter_unpack("<III32s", table):
            off = addr - flash["sh_addr"]
            assert 0 <= off < len(flash_bytes)
            name = flash_bytes[off:flash_bytes.index(0, off)].decode("ascii")
            assert name not in assets and start == end and 0 < count <= len(stream) - start
            raw = stream[start:start + count]
            assert sha256(raw).digest() == expected
            assets[name] = raw
            end = start + count
        assert end == len(stream)
        fonts = read("loom_571_font_deflate")
        assert len(fonts) == 2
        page, = read("loom_public_config_page")
        return assets, compressed, fonts, page


def packed_assets(assets):
    return {name: edit(name, raw) if name in CHANGED else raw for name, raw in assets.items()}


def build(old_map, old_elf, baseline_elf, new):
    if new.exists():
        raise ValueError("fresh output required")
    prev = PREVIOUS/"link_587.py"
    legacy = {"__file__": str(prev), "__name__": "link587_resource_reader"}
    exec(compile(exact(prev, BASE_SCRIPT_SHA), prev, "exec"), legacy)
    exact(baseline_elf, BASE_ELF_SHA)
    assets, old_stream, _, _ = elf_resources(baseline_elf)
    patched = b"".join(packed_assets(assets).values())
    def compress(raw):
        z = zlib.compressobj(9, wbits=-15)
        return z.compress(raw) + z.flush()
    if compress(b"".join(assets.values())) != old_stream:
        raise ValueError("local zlib did not reproduce sealed 587 SYSTEM stream")
    exact(PREVIOUS/"model_store_587.inc", STORAGE_SOURCE_SHA)
    script = ONBOARDING/"link_575.py"
    raw = exact(script, BASE_ONBOARDING_SHA).decode()

    with TemporaryDirectory(prefix="loom588-resource-overlay-") as tmp:
        folder = Path(tmp)
        legacy["unpack"](old_elf, folder)
        (folder/sha256(patched).hexdigest()).write_bytes(compress(patched))
        # The pinned pipeline uses an on-disk helper for a separate linking step.
        # Only expected input hashes may be loaded; decompression must match the input.
        original = BUDGET/"solid_assets.py"
        text = once(original.read_text(), "CAND = Path(__file__).resolve().parent",
                    f"CAND = Path({str(BUDGET)!r})")
        start = text.index("def deflate(raw):")
        stop = text.index("\ndef ", start+8)
        text = text[:start]+f'''def deflate(raw):
    value = (Path({str(folder)!r})/sha256(raw).hexdigest()).read_bytes()
    if zlib.decompress(value,-15) != raw: raise ValueError("pinned resource mismatch")
    return value

'''+text[stop:]
        codec = folder/"solid_assets.py"
        codec.write_text(text)
        spec = importlib.util.spec_from_file_location("solid_assets", codec)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        sys.modules["solid_assets"] = mod

        marker = "            mod.extra_native(files, source, pack)"
        raw = once(raw, marker, marker + '\n' + f'''            mod.patch_588(source, pack)
            files["main/ui_575.inc"] = Path({str(AT/"ui_588.inc")!r}).read_bytes()
            files["main/model_store_575.inc"] = Path({str(PREVIOUS/"model_store_587.inc")!r}).read_bytes()''')
        # The historical helper imports its own link_575 overlay by file path.
        # Point that load at a fresh closure, preserving the original CAND/OLD paths.
        overlay_path = folder/"native_overlay_588.py"
        raw = once(raw, "CAND=Path(__file__).resolve().parent", f"CAND=Path({str(ONBOARDING)!r})")
        raw = once(raw, 'str(Path(__file__).resolve())', f"{str(overlay_path)!r}")
        overlay_path.write_text(raw + f'''
def patch_588(folder, pack):
    import sys
    sys.path.insert(0, {str(AT)!r})
    try:
        from link_588 import elf_resources, patch_files
        assets, _, _, _ = elf_resources(Path({str(baseline_elf)!r}))
        patch_files(folder, pack, assets)
    finally:
        sys.path.pop(0)
''')
        context = {"__file__": str(overlay_path), "__name__": "fork_575_to_588"}
        exec(compile(overlay_path.read_text(), overlay_path, "exec"), context)
        context["build"](new, old_map)

if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for n in ("base_sta_map", "old_575_elf", "sealed_587_elf", "new_build"):
        cli.add_argument(n, type=Path)
    res = cli.parse_args()
    build(*(p.absolute() for p in vars(res).values()))
