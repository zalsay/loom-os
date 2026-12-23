"""605 production measurement: unchanged bounded decoder, better offline encoding only."""
import argparse
from hashlib import sha256
from pathlib import Path
import zlib

from link_605 import AT, P603, LINK603, ELF603, exact, once, render

def content(r):
    return r[0], r[2], r[3]

def build(sta_map,elf575,elf587,elf588,elf594,elf603,pack,output):
    from link_603 import elf_resources
    exact(elf603,ELF603)
    baseline=elf_resources(elf603)
    compressed=pack.read_bytes()
    assert zlib.decompress(compressed,-15)==b"".join(baseline[0].values())
    assert len(compressed)<len(baseline[1])
    def candidate_pack(raw):
        if zlib.decompress(compressed,-15)!=raw:
            raise ValueError("frozen compact stream differs from actual selected assets")
        return compressed
    def link594(source):
        # The verified 587 stream continues to be reproduced with zlib;
        # use the compact payload only for the new candidate's assets.
        source=once(source,'    program=dict(__name__="link_verified_588_native_fix",__file__=str(linker))',
            '''    source=once(source,"write_bytes(compress(patched))","write_bytes(candidate_pack(patched))")
    program=dict(__name__="link_verified_588_native_fix",__file__=str(linker),candidate_pack=candidate_pack)''')
        return once(source,'if elf_resources(output/"sta.elf")!=elf_resources(elf588):',
                    'if content(elf_resources(output/"sta.elf"))!=content(elf_resources(elf588)):')

    script=P603/"link_603.py"
    source=once(exact(script,LINK603).decode(),
                "source, resources, values = native_source(elf594)",
                "source, resources, values = render(elf594)")
    source=once(source,
                '    program = {"__file__": str(path), "__name__": "sealed_594_native_ui_overlay"}',
                '    linker=link594(linker)\n    program = {"__file__": str(path), "__name__": "sealed_594_native_ui_overlay",\n'
                '               "candidate_pack":candidate_pack,"content":content}')
    source=once(source,'if elf_resources(output/"sta.elf") != resources:',
                'if content(elf_resources(output/"sta.elf")) != content(resources):')
    program={"__file__":str(script),"__name__":"locked_605_target_link",
             "link594":link594,"candidate_pack":candidate_pack,"content":content,"render":render}
    exec(compile(source,script,"exec"),program)
    program["build"](sta_map,elf575,elf587,elf588,elf594,output)
    final=elf_resources(output/"sta.elf")
    if content(final)!=content(baseline) or final[1]!=compressed:
        raise ValueError("verify exact new payload and all unchanged decoded assets/fonts/page")
    print("compact fixed SYSTEM raw",len(compressed),sha256(compressed).hexdigest(),flush=True)

if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for name in ("sta_map","elf575","elf587","elf588","elf594","elf603","compact_system_stream","fresh_build"):
        cli.add_argument(name,type=Path)
    a=cli.parse_args()
    build(*(p.absolute() for p in vars(a).values()))
