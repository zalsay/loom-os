"""Compare two private NOR reads, or exercise partition staging in RAM. No serial I/O."""
from pathlib import Path
from hashlib import sha256
import json, struct, sys, zlib

EP=Path(__file__).resolve().parents[4]/'copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录'
OUT=EP/'2026-12-20-ep04-idea-624-tail-build'
IMAGE=OUT/'review-only'
REF=EP/'2026-12-19-ep04-idea-606-http-model-save-dev/606-main-app.bin'
REPORT=json.loads((OUT/'VERIFY.json').read_bytes())
INV=json.loads((EP/'2026-12-19-ep04-idea-623-vibe-first-606-usb/VIBE.BASELINE.json').read_bytes())['inventory']
def require(cond, message):
    if not cond:
        raise ValueError(message)

def sha(raw):
    return sha256(raw).hexdigest()

def records(data):
    require(len(data)==8192, 'otadata truncated')
    out=[]
    for i in (0,4096):
        seq,state,crc=struct.unpack_from('<I20xII',data,i)
        if data[i:i+32]==b'\xff'*32:
            continue
        require(0<seq<0xffffffff and zlib.crc32(data[i:i+4],0xffffffff)==crc,'invalid selector CRC or sequence')
        require(state in (2,3,4),'ambiguous or pending OTA state')
        if state==2:
            out.append(seq)
    require(out and len(set(out))==len(out),'no unique valid sequence')
    return dict(valid_sequences=out,selected_if_table_alone=['main_app','loom_app'][(max(out)-1)%2])

def trial(before):
    require(len(before)==0x1000000,'16 MiB read required')
    require(sha(before[0x8000:0x9000])==INV['partition_table_sha256'],'table differs')
    ref=REF.read_bytes()
    require(sha(ref)==REPORT['previous_app_sha256'] and before[0x210000:0x210000+len(ref)]==ref,'not 606')
    after=bytearray(before)
    spans=[]
    for file,at,cap in [('loom_system.bin',0xc00000,0x200000),('loom_ui.bin',0xe00000,0x200000),
                        ('loom_app.bin',0x500000,0x700000),('partition-table.bin',0x8000,4096)]:
        b=(IMAGE/file).read_bytes()
        require(REPORT['images'][file]==dict(bytes=len(b),sha256=sha(b)),'candidate changed')
        n=(len(b)+4095)&~4095
        require(0<n<=cap and not at%4096,'bad erase range')
        if at>=0x500000:
            require(before[at:at+n]==b'\xff'*n,'nonblank target: '+file)
        after[at:at+len(b)]=b
        spans.append(dict(file=file,offset=hex(at),erase_end_exclusive=hex(at+n),bytes=len(b)))
    require(before[:0x8000]==after[:0x8000] and before[0x9000:0x500000]==after[0x9000:0x500000],
            'protected area changed')
    return dict(ranges=spans,selector_unchanged=True,device_io=False,flash_ready=False)

def fixture():
    baseline=(Path(__file__).resolve().parents[2]/'.deps/display-build-496-stable-display/build/partition_table/partition-table.bin').read_bytes()
    media=bytearray(b'\xff'*0x1000000)
    media[0x8000:0x8000+len(baseline)]=baseline
    ref=REF.read_bytes()
    media[0x210000:0x210000+len(ref)]=ref
    report=trial(media)
    for pos in (0x500000,0xc00000,0xe00000,0x8000,0x210000):
        media[pos]^=1
        try: trial(media)
        except ValueError: pass
        else: raise AssertionError(pos)
        media[pos]^=1
    for seq in (1,2,3,4):
        ota=bytearray(b'\xff'*8192)
        struct.pack_into('<I20xII',ota,0,seq,2,zlib.crc32(struct.pack('<I',seq),0xffffffff))
        assert records(ota)['selected_if_table_alone']==('loom_app' if seq%2==0 else 'main_app')
        ota[28]^=1
        try: records(ota)
        except ValueError: pass
        else: raise AssertionError('bad CRC accepted')
    return dict(synthetic=True,refused_conflicts=5,selector_cases=8,**report)

if __name__=='__main__':
    if sys.argv[1:]==['--fixture']:
        result=fixture()
    elif len(sys.argv)==3:
        a,b=map(Path,sys.argv[1:])
        require(not a.samefile(b) and all(p.is_file() and not p.is_symlink() and p.stat().st_size==0x1000000 for p in (a,b)), 'two separate full reads required')
        raw=a.read_bytes()
        require(raw==b.read_bytes(),'backup mismatch')
        require(sha(raw[0x2000:0x8000])==INV['bootloader_sha256'],'bootloader changed')
        result=dict(synthetic=False,**records(raw[0x9000:0xb000]),**trial(raw))
    else:
        raise SystemExit('--fixture | PRIVATE_READ_1 PRIVATE_READ_2')
    print(json.dumps(result,indent=2))
