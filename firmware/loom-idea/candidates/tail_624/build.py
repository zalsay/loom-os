"""Offline only: put a 606-compatible application in ota_1 with two mapped resources."""
from hashlib import sha256
from pathlib import Path
import json, re, shutil, subprocess, sys
from capture_606 import HERE, old

ROOT = HERE.parents[3]
CACHE = ROOT/'firmware/.build-cache'
EP = ROOT/'copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录'
SYS = 'components/loom_system_assets'
FONT = 'vendor/loom_frozen_components/lvgl__lvgl/src/font'
FLAGS = '--flash-mode dio --flash-freq 80m --flash-size 16MB --elf-sha256-offset 0xb0 --flash-mmu-page-size 64KB --min-rev-full 0 --max-rev-full 99'.split()
TABLE = '4374c13acac9472e1a6a9c5ff2ab2bf9ed4a48c4791e68f788a757b90eb6ef27'

def layout(dest):
    sys.path.insert(0,str(CACHE/'builds/2026-12-15-claw-host-534/esp-idf/components/partition_table'))
    import gen_esp32part as pt
    pt.offset_part_table=0x8000
    source=(EP/'2026-11-28-ep04-idea-stock-layout-ota-460/stock-vibe041-partitions.csv').read_text()
    old_pt = pt.PartitionTable.from_csv(source)
    baseline = old_pt.to_binary().ljust(4096,b'\xff')
    assert sha256(baseline).hexdigest()==TABLE and len(old_pt)==8
    assert json.loads((EP/'2026-12-19-ep04-idea-623-vibe-first-606-usb/VIBE.BASELINE.json').read_bytes())['inventory']['partition_table_sha256']==TABLE
    csv = source[source.index('# Name'):].rstrip()+'''
loom_app,app,ota_1,0x500000,0x700000,
loom_system,data,0x42,0xc00000,0x200000,readonly
loom_ui,data,0x41,0xe00000,0x200000,readonly
'''
    new=pt.PartitionTable.from_csv(csv)
    new.verify()
    new.verify_size_fits(0x1000000)
    raw=new.to_binary()
    assert len(new)==11 and raw[:256]==baseline[:256] and pt.PartitionTable.from_binary(raw).to_binary()==raw
    assert new[-1].offset+new[-1].size==0x1000000
    (dest/'partitions.csv').write_text(csv)
    (dest/'partition-table.bin').write_bytes(raw.ljust(4096,b'\xff'))

def replace(path, pattern, fragment):
    data,n=re.subn(pattern,lambda _:fragment,path.read_text(),flags=re.S)
    if n!=1: raise ValueError((path,n))
    path.write_text(data)

def prepare(root,dest):
    original=CACHE/'loom606-inputs/606.elf'
    old.exact(original,'f5729594647547f6862636cca605ae038026bfdb782fcbea26773f69c3f78a07')
    assets,system,fonts,page=old.elf_resources(original)
    a,b=sorted(fonts,key=len)
    assert (len(assets),len(system),len(a),len(b))==(74,69937,5201,14776)
    ui=a+b
    hashes=''
    for name,blob in [('system',system),('ui',ui)]:
        (dest/f'loom_{name}.bin').write_bytes(blob)
        hashes+=f'#define {name.upper()}_BYTES {len(blob)}u\n'
        hashes+=f'static const unsigned char {name}_hash[32] = {{'+','.join(map(str,sha256(blob).digest()))+'};\n'
    (root/'main/tail_hashes.h').write_text(hashes)
    shutil.copyfile(HERE/'tail_mount.inc',root/'main/tail_mount.inc')
    replace(root/'main/main.c',r'void app_main\(void\)\n\{\n    l565_init\(\);','''#include "tail_mount.inc"
void app_main(void)
{
    if (!loom624_mount()) {
        ESP_LOGE("loom624", "Invalid application slot or resource partition");
        return;
    }
    l565_init();''')
    replace(root/SYS/'loom_system_assets_generated.h',r'static const unsigned char loom_system_deflate\[\] = \{.*?\};',
            'extern const unsigned char *loom624_system;')
    replace(root/SYS/'loom_571_cache.inc',r'loom_system_deflate, sizeof\(loom_system_deflate\)',
            'loom624_system, LOOM_SYSTEM_COMPRESSED_BYTES')
    for pt,offset,length in [(14,0,len(a)),(36,len(a),len(b))]:
        replace(root/FONT/f'lv_font_montserrat_{pt}.c',
                r'static LV_ATTRIBUTE_LARGE_CONST const uint8_t loom_571_font_deflate\[\] = \{.*?\};',
                f'extern const unsigned char *loom624_ui;\n#define FONT_OFFSET {offset}u\n#define FONT_LENGTH {length}u')
    replace(root/FONT/'loom_571_font_decoder.inc',r'loom_571_font_deflate, sizeof\(loom_571_font_deflate\)',
            'loom624_ui + FONT_OFFSET, FONT_LENGTH')

def build(base,work):
    assert __debug__ and not work.exists()
    work.mkdir(mode=0o700)
    dest=work/'images'
    dest.mkdir()
    layout(dest)
    root=work/'inputs'
    shutil.copytree(base/'inputs',root)
    prepare(root/'s31',dest)
    db=json.loads((base/'commands.json').read_bytes())
    def expand(args): return [a.replace(db['tmp'],str(root)) for a in args]
    def run(cmd):
        subprocess.run(cmd,cwd=db['cwd'],check=True,timeout=80)
    args=expand(db['link'])
    ar=Path(args[0]).with_name('riscv32-esp-elf-gcc-ar')
    for member,archive in [('main.c.obj','libmain.a'),('loom_system_assets.c.obj','libloom_system_assets.a'),
                            ('lv_font_montserrat_14.c.obj','liblvgl__lvgl.a'),('lv_font_montserrat_36.c.obj','liblvgl__lvgl.a')]:
        scope,={Path(x) for x in args if x.endswith('/'+archive)}
        assert scope.is_relative_to(root)
        compile_args=expand(db['compile'][member])
        assert Path(compile_args[-1]).is_relative_to(root)
        run(compile_args)
        run([ar,'r',scope,root/'s31'/member])
    elf=work/'624.elf'
    args[args.index('-o')+1]=str(elf)
    args=[f'-Wl,--Map={work}/624.map' if item.startswith('-Wl,--Map=') else item for item in args]
    run(args)
    run([sys.executable,'-I','-B','-m','esptool','--chip','esp32s31','elf2image',*FLAGS,
         '-o',dest/'loom_app.bin',elf])
    print('S31 link completed', (dest/'loom_app.bin').stat().st_size)

if __name__=='__main__':
    build(*(Path(p).resolve() for p in sys.argv[1:]))
