"""One USB Agent query per invocation. Prompt from stdin, progress to stderr, JSON result to stdout."""
import argparse, asyncio, hashlib, json, os, runpy, struct, sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from auth634 import sign,debug_key,provider

HELLO,ASK,READ,CLOSE=range(4)
IDLE,WAIT,OK,ERROR,BUSY,CLOSED=range(6)
HEADER=struct.Struct('<3sBQIIIHH')
PHASES=('queued','loading profile','loading Agent','calling model','using tools','saving history',
        'complete','failed','cancelled','Wi-Fi not ready','profile error','Agent initialization error',
        'timeout','model request or response failed')

class AskError(Exception): pass
def require(ok,msg='invalid USB Ask response'):
    if not ok: raise AskError(msg)

def check_text(text):
    body=text.encode('utf-8')
    require(1<=len(body)<=512 and text.strip() and all((ord(c)>=32 and ord(c)!=127) or c in '\n\r\t' for c in text),
            'expected 1 to 512 UTF-8 bytes of nonempty text')
    return body

def packet(op,ref=b'',tail=b''):
    return b'LQ1'+bytes([op])+ref+tail

def decode(raw,boot,ref=None):
    require(HEADER.size<=len(raw)<=HEADER.size+768)
    tag,state,b,s,i,progress,offset,total=HEADER.unpack_from(raw)
    require(tag==b'LQ1' and b==boot and s and i)
    if ref is not None: require(raw[4:20]==ref[:16],'USB boot, session or request changed')
    payload=raw[HEADER.size:]
    if state in (OK,ERROR):
        require(0<len(payload) and offset+len(payload)<=total<=3072)
    else:
        require(not payload and not offset and not total)
    return state,progress,offset,total,payload

def describe(progress):
    stage=progress&255
    family=(progress>>8)&255
    return dict(stage=PHASES[stage] if stage<len(PHASES) else 'unknown',
                http=f'{family}xx' if family else None)

async def ask(rpc,boot,secret,text,*,delay=.45,report=None):
    prompt=check_text(text)
    hello=await rpc(packet(HELLO))
    state,*_=decode(hello,boot)
    require(state==IDLE,'USB Ask busy')
    ref=hello[4:20]+os.urandom(16)
    signed=sign(secret,packet(ASK,ref,prompt))
    release=True
    try:
        # Never retry a submission, including on receipt loss.
        state,*_=decode(await rpc(signed),boot,ref)
        if state==BUSY:
            release=False
            raise AskError('Agent busy or unavailable')
        require(state==WAIT)
        result=bytearray()
        last=None
        expected=None
        async with asyncio.timeout(108):
            while True:
                if not result: await asyncio.sleep(delay)
                r=await rpc(packet(READ,ref,struct.pack('<H',len(result))))
                state,prog,offset,total,part=decode(r,boot,ref)
                if prog!=last and report: report(describe(prog))
                last=prog
                if state==WAIT:
                    require(not result)
                    continue
                require(state in (OK,ERROR) and offset==len(result))
                if expected is None: expected=(state,total,prog)
                require(expected==(state,total,prog))
                result.extend(part)
                if len(result)==total: break
        value=result.decode('utf-8')
        return {'ok':state==OK,'request':int.from_bytes(ref[12:16],'little'),
                **describe(prog),('reply' if state==OK else 'error'):value}
    finally:
        if release:
            try:
                closed=await asyncio.wait_for(rpc(packet(CLOSE,ref)),3)
                require(decode(closed,boot,ref)[0]==CLOSED)
            except Exception:
                print('USB close unconfirmed; no resubmission. The device expires abandoned requests.',file=sys.stderr)

async def connected(text):
    root=HERE.parents[3]
    archive=root/'copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录'
    lib=runpy.run_path(str(archive/'2026-12-20-ep04-idea-632-install-631/readback.py'))
    usb,base,wire=(lib[k] for k in ('usb','base','wire'))
    require(Path(sys.executable)==usb.PYTHON,'use the pinned Iris Python')
    meta=json.loads((archive/'2026-12-20-ep04-idea-634-usb-ask/BUILD.json').read_bytes())
    if text is not None:
        check_text(text)
        secret=debug_key()
        require(hashlib.sha256(provider.public(secret)).hexdigest()==meta['debug_key_sha256'],'debug identity mismatch')
    pair=base.usb_pair(base.APP_PRODUCT,idle=True)
    hub=usb.IrisHub(instance_id='loom-634-usb-ask')
    try:
        for path in usb.PORTS.values(): await hub.add_usb(path)
        boot=await usb.paired_boot(hub,pair[0],timeout=8)
        status=await base.status(hub)
        require(base.matches(status,boot,meta['elf_sha256'],'normal') and status['crash_count']==0,
                'expected normal 634 firmware; no prompt sent')
        async def rpc(payload):
            return await asyncio.wait_for(hub.rpc(usb.DEVICE,wire.SERVICE,wire.METHOD,payload,deadline_ms=2200),3)
        if text is None:
            raw=await rpc(b'A')
            require(len(raw)==12 and int.from_bytes(raw[:8],'little')==boot)
            value=int.from_bytes(raw[8:],'little')
            return dict(ok=True,worker=value>>16,**describe(value))
        def report(row): print(json.dumps(row),file=sys.stderr,flush=True)
        return await ask(rpc,boot,secret,text,report=report)
    finally:
        await hub.close()

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--status',action='store_true',help='read worker status without submitting a question')
    args=cli.parse_args()
    try:
        text=None if args.status else sys.stdin.buffer.read(515).decode('utf-8').removesuffix('\n').removesuffix('\r')
        result=asyncio.run(asyncio.wait_for(connected(text),135))
    except AskError as exc:
        result={'ok':False,'error':str(exc)}
    except (KeyboardInterrupt,Exception) as exc:
        result={'ok':False,'error':type(exc).__name__,'note':'No automatic retry. Submission may be unconfirmed.'}
    print(json.dumps(result,ensure_ascii=True))
    return 0 if result['ok'] else 1
if __name__=='__main__': sys.exit(main())
