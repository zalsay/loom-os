"""No independent opening self-check; retains the actual protected model record."""
import argparse
import hashlib
import importlib.util
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import zlib

from elftools.elf.elffile import ELFFile

AT=Path(__file__).resolve().parent
BASE=AT.with_name("local_onboarding_575")/"link_575.py"
OLD_ELF_SHA="24983606fc9a6ac8b0ae9ff5fea972abdd2502fcb00d08cd6f2c9f05d2490b80"
BASE_SHA="b78d21806de4e7b531f05b9d39530fbabb965fda6ebe51e3fc180ba9b0ac8e65"
BUDGET=AT.with_name("idea_sta_budget_571")

def unpack(original, folder):
    if original.is_symlink() or hashlib.sha256(original.read_bytes()).hexdigest()!=OLD_ELF_SHA:
        raise ValueError("expected exact sealed 575 ELF")
    with original.open("rb") as f:
        elf=ELFFile(f)
        symbols=elf.get_section_by_name(".symtab")
        for name, qty in (("loom_system_deflate",1),("loom_571_font_deflate",2),
                          ("loom_public_config_page",1)):
            members=symbols.get_symbol_by_name(name)
            if not members or len(members)!=qty:
                raise ValueError("unexpected resource symbols")
            for sym in members:
                part=elf.get_section(sym["st_shndx"])
                start=sym["st_value"]-part["sh_addr"]
                value=part.data()[start:start+sym["st_size"]]
                if name=="loom_public_config_page":
                    if value[:4]!=b"\x1f\x8b\x08\x00":
                        raise ValueError("unexpected static page gzip wrapper")
                    value=value[10:-8]
                raw=zlib.decompress(value,-15)
                (folder/hashlib.sha256(raw).hexdigest()).write_bytes(value)

def main():
    cli=argparse.ArgumentParser()
    cli.add_argument("base_sta_map",type=Path); cli.add_argument("old_575_elf",type=Path)
    cli.add_argument("new_build",type=Path)
    a=cli.parse_args()
    if a.new_build.exists(): cli.error("fresh output required")
    raw=BASE.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=BASE_SHA: raise ValueError("baseline linker changed")
    raw=raw.decode()
    needle='            mod.extra_native(files, source, pack)'
    if raw.count(needle)!=1: raise ValueError("overlay link hook changed")
    hook=(needle+'\n'+'            files["main/ui_575.inc"] = Path({ui!r}).read_bytes()\n'
          '            files["main/model_store_575.inc"] = Path({store!r}).read_bytes()').format(
                ui=str(AT/"ui_587.inc"),store=str(AT/"model_store_587.inc"))
    raw=raw.replace(needle,hook,1)
    with TemporaryDirectory(prefix="loom587-pinned-resources-") as d:
        folder=Path(d)
        unpack(a.old_575_elf.absolute(),folder)
        original=BUDGET/"solid_assets.py"
        text=original.read_text()
        marker='CAND = Path(__file__).resolve().parent'
        if text.count(marker)!=1: raise ValueError("asset recipe changed")
        text=text.replace(marker,f'CAND = Path({str(BUDGET)!r})')
        start=text.index("def deflate(raw):")
        stop=text.index("\ndef ",start+8)
        text=text[:start]+f'''def deflate(raw):
    value = (Path({str(folder)!r})/sha256(raw).hexdigest()).read_bytes()
    if zlib.decompress(value,-15) != raw: raise ValueError("resource bytes differ from 575")
    return value

'''+text[stop:]
        codec=folder/"solid_assets.py"
        codec.write_text(text)
        spec=importlib.util.spec_from_file_location("solid_assets",codec)
        mod=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        sys.modules["solid_assets"]=mod
        ns={"__file__":str(BASE),"__name__":"fork_link575_to_584"}
        exec(compile(raw,str(BASE),"exec"),ns)
        ns["build"](a.new_build.absolute(),a.base_sta_map.absolute())

if __name__=="__main__": main()
