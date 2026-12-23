"""Link a Wi-Fi remembering measurement over pinned 603/594 with unchanged assets."""
import argparse
from pathlib import Path
from hashlib import sha256
import sys

from render_source_605 import AT, exact, once, render

P603=AT.with_name("loom_setup_theme_603")
LINK603="a2ccd8ee38f15a739f1e90eb5b82701f8ecc245eebfb365cf4e32485596ca1de"
ELF603="37c2041a973c851f9cac048115c02ba1cd4b926186358c7ddee84d9e0c3741dc"

def build(sta_map, elf575, elf587, elf588, elf594, elf603, output):
    from link_603 import elf_resources
    exact(elf603,ELF603)
    path=P603/"link_603.py"
    source=once(exact(path,LINK603).decode(),
                "source, resources, values = native_source(elf594)",
                "source, resources, values = render(elf594)")
    program={"__file__":str(path),"__name__":"locked_605_target_link","render":render}
    exec(compile(source,path,"exec"),program)
    program["build"](sta_map,elf575,elf587,elf588,elf594,output)
    if elf_resources(output/"sta.elf")!=elf_resources(elf603):
        raise ValueError("website, UI Lua and fonts must exactly match 603")

if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for name in ("sta_map","elf575","elf587","elf588","elf594","elf603","fresh_build"):
        cli.add_argument(name,type=Path)
    a=cli.parse_args()
    build(*(p.absolute() for p in vars(a).values()))
