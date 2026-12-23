"""Read one App gesture summary from the 660 USB status service; no device action."""
from pathlib import Path
import asyncio,json,runpy,sys
ROOT=Path(__file__).resolve().parents[3]
ARCHIVE=ROOT/'copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录'
WHY=('idle','start','outside','tracking','armed','short','cancel','timeout','multi','io','swipe','tap')
ZONE=('outside','above_grip','footer','grip')

def decode(raw,boot):
    if len(raw)!=12 or int.from_bytes(raw[:8],'little')!=boot:
        raise ValueError('unexpected USB boot or length')
    v=int.from_bytes(raw[8:],'little')
    if (v&31)>=len(WHY): raise ValueError('unexpected gesture code')
    return dict(mounted=bool(v>>31),sequence=(v>>23)&255,zone=ZONE[v>>21&3],
                samples=v>>13&255,peak_up_px=v>>5&255,result=WHY[v&31])

async def read():
    src=runpy.run_path(str(ARCHIVE/'2026-12-20-ep04-idea-659-install-658/readback.py'))
    usb,base,wire,need=[src[k] for k in ('usb','base','wire','need')]
    need(Path(sys.executable)==usb.PYTHON,'use pinned Iris Python')
    expected=json.loads((ARCHIVE/'2026-12-20-ep04-idea-660-home-route/BUILD.json').read_bytes())['elf_sha256']
    pair=base.usb_pair(base.APP_PRODUCT,idle=True)
    hub=usb.IrisHub(instance_id='loom-660-grip')
    try:
        for path in usb.PORTS.values(): await hub.add_usb(path)
        boot=await usb.paired_boot(hub,pair[0],timeout=8)
        need(base.matches(await base.status(hub),boot,expected,'normal'),'expected normal 660')
        return decode(await hub.rpc(usb.DEVICE,wire.SERVICE,wire.METHOD,b'G',deadline_ms=1500),boot)
    finally: await hub.close()

if __name__=='__main__':
    print(json.dumps(asyncio.run(asyncio.wait_for(read(),16))))
