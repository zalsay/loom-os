"""Run the exact migration against disposable, file-backed package directories."""
from pathlib import Path
import subprocess, sys, tempfile
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_cleanup import HERE, ARCHIVE, ROWS, header

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    header(root)
    (root/'test.c').write_text("""
#include <errno.h>
#include <stdatomic.h>
#include <sys/stat.h>
#include <stdio.h>
#define LOOM_ROOT_DIR "."
#include "cleanup.inc"
int main(void) {
    atomic_store(&cleanup_result, cleanup666());
    printf("%u", atomic_load(&cleanup_result));
}
""")
    subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I',HERE,'-I',root,
                    root/'test.c','-o',root/'migrate'],check=True)
    files = {r['path']:(ARCHIVE/r['source']).read_bytes() for r in ROWS}
    old = [r['path'] for r in ROWS[:6]]
    for name in ['packages/agent-a.lna','packages/agent-b.lna','apps/org.loom-os.reef/manifest.json',
                 'data/org.loom-os.reef/save.json','http-inbox/other.json','packages/extra.json',
                 'state/wifi','model-profile-dev-606']:
        files[name] = b'unchanged'
    for case in ['all','missing-old','missing-lite','changed-old','changed-lite','already-consumed']:
        d = root/case
        expected = files.copy()
        if case == 'missing-old': del expected[old[0]]
        if case == 'missing-lite': del expected[ROWS[7]['path']]
        if case.startswith('changed'):
            name = old[-1] if case == 'changed-old' else ROWS[6]['path']
            expected[name] = b'!' + expected[name][1:]
        if case == 'already-consumed': expected['.pkg-clean-666'] = b'1'
        for name,data in expected.items():
            f = d/name
            f.parent.mkdir(parents=True,exist_ok=True)
            f.write_bytes(data)
        def check(status):
            got = int(subprocess.check_output([root/'migrate'],cwd=d))
            assert got == status,(case,got,status)
            assert {str(f.relative_to(d)):f.read_bytes() for f in d.rglob('*') if f.is_file()} == expected
        expected['.pkg-clean-666'] = b'1'
        if case in ('all','missing-old'):
            for name in old: expected.pop(name,None)
            check(319 if case == 'all' else 318)
            check(768)
            (d/old[0]).write_bytes(files[old[0]])
            expected[old[0]] = files[old[0]]
            check(1536)
        else:
            check(1536 if case == 'already-consumed' else 1024)
        print('PASS',case,'including exact remaining tree')
