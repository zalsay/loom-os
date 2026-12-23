"""Relink the exact 588 candidate with its native setup entry under the display lock."""
import argparse
from hashlib import sha256
from pathlib import Path
import sys

AT=Path(__file__).resolve().parent
PREV=AT.with_name("idle_cleanup_588")
LINK_PIN="ca71a7793ce354c4e7765dbbe40cba5235191ed76471635f984de3d8ba315e93"
UI_PIN="e23e8c6b8b60bb37b23d86a15d0b03af1b038ec7dfdb1301e79e4a8918bfb285"

sys.path.insert(0,str(PREV))
from link_588 import elf_resources, exact
from runtime_588 import once

OLD_ELF="746cc4c57b9836035eb53d7667db681b22c013d1edb736748c3b5b23917128df"

def build(sta_map, elf575, elf587, elf588, output):
    exact(elf588,OLD_ELF)
    exact(PREV/"ui_588.inc",UI_PIN)
    linker=PREV/"link_588.py"
    source=exact(linker,LINK_PIN).decode()
    source=once(source,'str(AT/"ui_588.inc")',repr(str(AT/"ui_594.inc")))
    program=dict(__name__="link_verified_588_native_fix",__file__=str(linker))
    exec(compile(source,linker,"exec"),program)
    program["build"](sta_map,elf575,elf587,output)
    if elf_resources(output/"sta.elf")!=elf_resources(elf588):
        raise ValueError("594 should preserve every embedded Lua module, font and the static page")

if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for name in ("sta_map","elf575","elf587","elf588","fresh_build"):
        cli.add_argument(name,type=Path)
    a=cli.parse_args()
    build(*(x.absolute() for x in vars(a).values()))
