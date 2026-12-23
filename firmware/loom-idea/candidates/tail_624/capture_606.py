"""Reproduce the locked 606 and preserve its temporary cross-link inputs privately."""
from pathlib import Path
import sys
import json
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.with_name('http_plain_save_606')))
import link_606 as old

def capture(dest):
    inputs = HERE.parents[2] / '.build-cache/loom606-inputs'
    dest.mkdir(mode=0o700)
    run = subprocess.run
    commands = {}
    def trace(args, *a, **kw):
        result = run(args, *a, **kw)
        if isinstance(args, (list, tuple)) and args:
            argv = list(map(str, args))
            if '-o' in argv and '-c' in argv and argv[0].endswith('riscv32-esp-elf-gcc'):
                output = Path(argv[argv.index('-o') + 1])
                if output.parent.name == 's31':
                    commands[output.name] = argv
            if argv[0].endswith('riscv32-esp-elf-g++') and '-o' in argv and any(s.endswith('/sta_static.o') for s in argv):
                tmp = Path(argv[argv.index('-o')+1]).parent.parent
                assert (tmp/'s31/main/main.c').is_file() and tmp.is_absolute()
                root = dest/'inputs'
                root.mkdir(mode=0o700)
                shutil.copytree(tmp/'s31',root/'s31')
                for arg in set(argv):
                    p = Path(arg)
                    if p.is_relative_to(tmp) and p.suffix in ('.o','.a'):
                        target = root/p.relative_to(tmp)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        if not target.exists():
                            shutil.copyfile(p,target)
                (dest/'commands.json').write_text(json.dumps(dict(tmp=str(tmp),cwd=str(kw['cwd']),
                    link=argv,compile=commands),indent=2))
        return result
    subprocess.run = trace
    try:
        old.build(inputs/'sta.map', *(inputs/f'{i}.elf' for i in (575,587,588,594,603,605)),
                  inputs/'SYSTEM.DEFLATE',dest/'baseline')
    finally:
        subprocess.run = run
    assert (dest/'commands.json').exists()
    assert old.elf_resources(inputs/'606.elf') == old.elf_resources(dest/'baseline/sta.elf')

if __name__ == '__main__':
    capture(Path(sys.argv[1]).resolve())
