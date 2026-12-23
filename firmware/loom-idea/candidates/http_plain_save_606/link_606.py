"""Offline S31 link using the sealed 605 UI, assets and retained Vibe layout."""
import argparse
import gzip
from hashlib import sha256
from pathlib import Path
import sys

AT = Path(__file__).resolve().parent
P605 = AT.with_name("wifi_remember_605")
P571 = AT.with_name("idea_sta_budget_571")
sys.path.insert(0, str(P605))
from render_source_605 import exact, once, render
from link_603 import elf_resources

ELF605 = "f7c8a805b98a898a002b68aa6be7e8289f756ffda92e3bebb5a97a0d6e3816cf"
LINK605 = "f28987094dded95ebede59c25028f5c85c1b488f814ec761f97df7e8b43e2439"
UI605 = "b2a53bfdc92054376fd2cb8e2a1e8cd34c9323cf5c9a9e1dc0cc26517a15d014"
ROUTE571 = "7271a6db86686fee4218b0898559c4d56edf55a276fcdccd0ea693e5381c5c01"


def native(elf594):
    ui, resources, theme = render(elf594)
    if sha256(ui.encode()).hexdigest() != UI605:
        raise ValueError("605 Wi-Fi/UI baseline drift")
    # The encrypted Wi-Fi codec still needs 587's platform headers, allocator
    # and key slot check, but not its encrypted model record implementation.
    old = (AT.with_name("model_no_selftest_587")/"model_store_587.inc").read_text()
    common = old[old.index('#include "esp_heap_caps.h"'):old.index("typedef struct")]
    common = once(common, '#define M575_FILE "/nand/loom-os/model-profile-v1"\n', '')
    ui = once(ui, '#include "model_store_575.inc"', common + f'#include "{AT}/ui_606.inc"')
    ui = once(ui, 'Secure device storage unavailable.', 'Model storage unavailable.')
    return ui, resources, theme


def route_module(path):
    """Use the original SDK compiler flags and generate a matching route receipt."""
    src = exact(P571/"compact_route.py", ROUTE571).decode()
    html = AT/"model_config_form.html"
    src = once(src, "CAND = Path(__file__).resolve().parent", f"CAND = Path({str(P571)!r})")
    src = src[:src.index('PIN = ')] + f'''PIN = "{sha256(html.read_bytes()).hexdigest()}"

def payload():
    raw = Path({str(html)!r}).read_bytes()
    return raw, gzip.compress(raw, mtime=0)


''' + src[src.index("def replace_legacy_header"):]
    src = once(src, 'CAND / "sta_static.c"', repr(str(AT/"sta_static_606.c")))
    src = once(src, 'methods=["GET","HEAD"]', 'methods=["GET","HEAD","POST"]')
    src = once(src, "linked_only=True", "linked_only=False")
    path.write_text(src)


def build(sta_map, elf575, elf587, elf588, elf594, elf603, elf605, compact_stream, output):
    if not __debug__:
        raise RuntimeError("baseline checks require Python assertions")
    exact(elf605, ELF605)
    old = elf_resources(elf605)
    if old[1] != compact_stream.read_bytes():
        raise ValueError("wrong 605 embedded stream")
    # Extend the pinned chain in memory. Only replace the page equality check:
    # every other asset is compared with the previous ELF after linking.
    script = P605/"link_605_compact.py"
    src = exact(script, LINK605).decode()
    src = once(src, "return r[0], r[2], r[3]", "return r[0], r[2]")
    # Install the route compiler in the temporary 575 module before build().
    hook = '        context["build"](new, old_map)'
    overlay = '        context["page_module"] = route_module; ' + hook.lstrip()
    src = once(src, '    program=dict(__name__="link_verified_588_native_fix",__file__=str(linker),candidate_pack=candidate_pack)',
               f'    source=once(source,{hook!r},{overlay!r})\n'
               '    program=dict(__name__="link_verified_588_native_fix",__file__=str(linker),'
               'candidate_pack=candidate_pack,route_module=route_module)')
    src = once(src, '"candidate_pack":candidate_pack,"content":content}',
               '"candidate_pack":candidate_pack,"content":content,"route_module":route_module}')
    src = once(src, '"content":content,"render":render}', '"content":content,"render":render,"route_module":route_module}')
    scope = dict(__file__=str(script), __name__="link_606", route_module=route_module)
    exec(compile(src, script, "exec"), scope)
    scope["render"] = native
    scope["build"](sta_map, elf575, elf587, elf588, elf594, elf603, compact_stream, output)
    new = elf_resources(output/"sta.elf")
    if new[:3] != old[:3] or gzip.decompress(new[3]) != (AT/"model_config_form.html").read_bytes():
        raise ValueError("linked resources or HTML differ from expected content")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("sta_map","elf575","elf587","elf588","elf594","elf603","elf605","compact_system_stream","fresh_build"):
        cli.add_argument(name, type=Path)
    build(*(p.absolute() for p in vars(cli.parse_args()).values()))
