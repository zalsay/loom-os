"""Independent BIN, decoded resource, native boot path and host failure checks."""
from pathlib import Path
from hashlib import sha256
import json, struct, subprocess, sys, zlib
from elftools.elf.elffile import ELFFile
from esptool.bin_image import LoadFirmwareImage
from build import HERE, EP, CACHE, TABLE, old

def digest(data):
    return sha256(data).hexdigest()

def verify(work):
    assert __debug__
    folder=work/'images'
    raw=(folder/'loom_app.bin').read_bytes()
    elf=work/'624.elf'
    table=(folder/'partition-table.bin').read_bytes()
    previous=(HERE.parents[1]/'.deps/display-build-496-stable-display/build/partition_table/partition-table.bin').read_bytes()
    assert len(table)==4096 and digest(previous.ljust(4096,b'\xff'))==TABLE
    assert table[:256]==previous[:256]
    for i,(n,t,s,o,l,f) in enumerate([('loom_app',0,17,0x500000,0x700000,0),
                                    ('loom_system',1,66,0xc00000,0x200000,2),
                                    ('loom_ui',1,65,0xe00000,0x200000,2)]):
        assert struct.unpack_from('<HBBII16sI',table,256+i*32)==(0x50aa,t,s,o,l,n.encode().ljust(16,b'\0'),f)
    oldbin=(EP/'2026-12-19-ep04-idea-606-http-model-save-dev/606-main-app.bin').read_bytes()
    assert digest(oldbin)=='b5cac30d047756d99738cf966001c1ff4ebb59b9aa9983e07d2926876941ffee'
    image=LoadFirmwareImage('esp32s31',raw)
    assert image.chip_id==32 and image.append_digest and image.calc_digest==image.stored_digest
    assert image.calculate_checksum()==image.checksum and image.data_length+32==len(raw)<=0x700000
    assert raw[176:208].hex()==digest(elf.read_bytes()) and raw[:4]==oldbin[:4]
    assets,system,fonts,page=old.elf_resources(CACHE/'loom606-inputs/606.elf')
    ui=(folder/'loom_ui.bin').read_bytes()
    assert system==(folder/'loom_system.bin').read_bytes() and ui==b''.join(sorted(fonts,key=len))
    assert page in raw and all(b not in raw for b in [system,*fonts])
    assert all(k in raw for k in (b'/nand/loom-os/model-profile-dev-606\0',b'/nand/loom-os/wifi-sta-v1\0',
        b'/nand/loom-os/state/loom-usb-install-v1\0',b'/loom/config\0',b'loom_system\0',b'loom_ui\0'))
    with elf.open('rb') as stream:
        e=ELFFile(stream)
        flash=e.get_section_by_name('.flash.rodata')
        r=flash.data()
        assert r in raw
        wanted={'loom_system_asset_records','loom_system_whole_sha','loom_571_font_sha','system_hash','ui_hash'}
        sym={k:[] for k in wanted}
        for entry in e.get_section_by_name('.symtab').iter_symbols():
            if entry.name in wanted:
                j=entry['st_value']-flash['sh_addr']
                assert 0<=j<=len(r)-entry['st_size']
                sym[entry.name].append(r[j:j+entry['st_size']])
    for name,blob in [('system_hash',system),('ui_hash',ui)]:
        assert sym[name]==[sha256(blob).digest()]
    assert sorted(sym['loom_571_font_sha'])==sorted(sha256(zlib.decompress(f,-15)).digest() for f in fonts)
    data=zlib.decompress(system,-15)
    assert sym['loom_system_whole_sha']==[sha256(data).digest()]
    index,=sym['loom_system_asset_records']
    pos=0
    names=set()
    for ptr,off,n,h in struct.iter_unpack('<III32s',index):
        at=ptr-flash['sh_addr']
        assert 0<=at<len(r)
        name=r[at:r.index(0,at)].decode('ascii')
        assert name not in names and pos==off and assets[name]==data[pos:pos+n]
        assert sha256(assets[name]).digest()==h
        names.add(name)
        pos+=n
    assert names==set(assets) and len(names)==74 and pos==len(data)
    compiler=json.loads((work.parent/'base/commands.json').read_text())['link'][0]
    dump=Path(compiler).with_name('riscv32-esp-elf-objdump')
    def calls(name,*targets):
        body=subprocess.check_output([dump,'--disassemble='+name,elf],timeout=10,text=True)
        for target in targets: assert '<'+target+'>' in body,(name,target)
        return body
    boot=calls('app_main','loom624_mount','l565_init','loom_platform_boot_launcher')
    assert boot.index('<loom624_mount>')<boot.index('<l565_init>')
    assert calls('loom624_mount','esp_ota_get_running_partition').count('<loom624_map>')==2
    calls('loom624_map','esp_partition_find_first','esp_partition_mmap','loom_system_sha256','memcmp')
    calls('esp_iris_platform_mark_healthy','__wrap_esp_ota_mark_app_valid_cancel_rollback','recovery_write')
    calls('__wrap_esp_ota_mark_app_valid_cancel_rollback','esp_ota_mark_app_valid_cancel_rollback')
    calls('loom_form_submit','m575_load','m575_save','m606_write.part.0')
    calls('m584_storage_worker','l605_crypt','m575_save')
    test=work/'mount_test'
    subprocess.run(['cc','-Werror','-Wall','-Wextra','-fsanitize=address,undefined','-I',work/'inputs/s31/main',
                    HERE/'test_mount.c','-o',test],check=True,timeout=30)
    result=subprocess.check_output([test],cwd=folder,timeout=10,text=True).strip()
    report=dict(candidate=624,base=606,device_io=False,flashed=False,rom_backup_verified=False,
        layout='8 preserved + ota_1 / loom_system / loom_ui',previous_table_sha256=TABLE,
        main_bytes=len(raw),free_bytes=0x700000-len(raw),savings=len(oldbin)-len(raw),
        elf_sha256=raw[176:208].hex(),system_files=len(names),font_planes=len(fonts),
        resource_test=result,previous_app_sha256=digest(oldbin),
        images={p.name:dict(bytes=p.stat().st_size,sha256=digest(p.read_bytes())) for p in sorted(folder.glob('*.bin'))})
    print(json.dumps(report,indent=2))

if __name__=='__main__':
    verify(Path(sys.argv[1]).resolve())
