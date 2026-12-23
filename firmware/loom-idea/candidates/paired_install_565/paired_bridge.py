"""Pair one Mac locally or serve one authenticated Install-catalog open on sealed 565."""
import argparse
import asyncio
from contextlib import asynccontextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys

CAND=Path(__file__).resolve().parent
sys.path.insert(0,str(CAND.with_name("install_bridge_560")))
import bridge as http
sys.path.pop(0)

# Exact offline 565 build; do not trust an arbitrary modified receipt.
from sealed import RECEIPT_SHA, IMAGE_SHA, ELF_SHA, IMAGE_BYTES
TOKEN=48
SIG=64
MARK=12
PUB=65
CHALLENGE=b"\x02\x03"
PAIR=b"\x02\x01"
PAIR_STATE=b"\x02\x02"
PROOF=b"\x02\x04"


def sealed(path):
    if (path.is_symlink() or not path.is_file() or path.stat().st_size>4096
            or sha256(path.read_bytes()).hexdigest()!=RECEIPT_SHA):
        raise ValueError("expected exact sealed 565 result")
    row=json.loads(path.read_bytes())
    app=row["app"]
    if (row["candidate"], app["partition"], app["bytes"], app["sha256"], app["embedded_elf_sha256"]) != (
        "565","main_app",IMAGE_BYTES,IMAGE_SHA,ELF_SHA):
        raise ValueError("565 image metadata mismatch")
    image=path.with_name("loom-idea-565-main-app.bin")
    if (image.is_symlink() or not image.is_file() or image.stat().st_size!=IMAGE_BYTES
            or sha256(image.read_bytes()).hexdigest()!=IMAGE_SHA):
        raise ValueError("exact 565 app image required")
    return ELF_SHA


def fingerprint(key):
    if len(key)!=PUB or key[0]!=4:
        raise ValueError("expected P-256 X9.63 public key")
    mark=sha256(key).digest()[:MARK]
    code=mark.hex().upper()
    return mark," ".join(code[i:i+8] for i in range(0,24,8))


class Identity:
    def __init__(self, helper, path):
        self.helper=helper
        self.path=path
        self.wrapper=None
        self.public=None

    def invoke(self, op,data=b""):
        result=subprocess.run([self.helper,op],input=data,capture_output=True,timeout=4)
        if result.returncode:
            raise http.Rejected("Mac Secure Enclave key unavailable (no software fallback)")
        return result.stdout

    def load(self, create=False):
        d=self.path.parent
        if create: d.mkdir(mode=0o700,exist_ok=True)
        meta=d.lstat()
        if not stat.S_ISDIR(meta.st_mode) or meta.st_uid!=os.getuid() or meta.st_mode&0o077:
            raise ValueError("Mac identity directory permissions are not private")
        try: fd=os.open(self.path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        except FileNotFoundError:
            if not create: raise http.Rejected("pair this Mac first") from None
            new=self.invoke("new")
            key,wrapped=new[:PUB],new[PUB:]
            fingerprint(key)
            if not 1<=len(wrapped)<=2048 or self.invoke("public",wrapped)!=key:
                raise ValueError("Secure Enclave key round-trip failed")
            tmp=d/("pending-"+secrets.token_hex(16))
            fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            try:
                with os.fdopen(fd,"wb") as stream:
                    stream.write(wrapped)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.link(tmp,self.path)   # no replace or identity overwrite
            finally:
                tmp.unlink()
            self.wrapper,self.public=wrapped,key
            return self
        with os.fdopen(fd,"rb") as stream:
            info=os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077
                    or not 1<=info.st_size<=2048):
                raise ValueError("Mac identity file is not private or has wrong size")
            self.wrapper=stream.read(2049)
        if len(self.wrapper)!=info.st_size:
            raise ValueError("Mac identity changed")
        self.public=self.invoke("public",self.wrapper)
        fingerprint(self.public)
        return self

    def sign(self, challenge):
        if len(challenge)!=TOKEN or self.wrapper is None: raise ValueError("invalid challenge or identity")
        sig=self.invoke("sign",challenge+self.wrapper)
        if len(sig)!=SIG: raise ValueError("expected P256 raw signature")
        return sig


@asynccontextmanager
async def device(args):
    elf=sealed(args.build_receipt)
    sys.path.insert(0,str(http.SDK))
    from iris_gateway.discovery import resolve_usb_port,usb_endpoint
    from iris_gateway.hub import IrisHub
    from iris_gateway.session import DeviceError
    day_ports={"control":args.control,"data":args.data}
    rows={role:resolve_usb_port(path) for role,path in day_ports.items()}
    for role,row in rows.items():
        if (not row or row["vid"]!=0x303a or row["pid"]!=0x4002 or row["link_role"]!=role
                or row["product"]!="Loom IDEA compile candidate" or row["serial_number"]!=args.device_id[-12:]
                or not row.get("location")):
            raise http.Rejected("USB endpoints do not identify the selected development board")
    if rows["control"]["location"].split(":")[0]!=rows["data"]["location"].split(":")[0]:
        raise http.Rejected("USB endpoints differ")
    hub=IrisHub(instance_id="loom-idea-565-paired-install")
    def pair_boot():
        snap=hub.device_snapshot(args.device_id) or {}
        c,d=(snap.get(role+"_link") or {} for role in ("control","data"))
        if (any(x.get("device_id")!=args.device_id for x in (snap,c,d)) or
            c.get("endpoint")!=usb_endpoint(rows["control"]) or d.get("endpoint")!=usb_endpoint(rows["data"])):
            raise http.Rejected("USB pair changed")
        boot=int(c.get("boot_id") or 0)
        if not boot or boot!=int(d.get("boot_id") or 0) or boot!=int(snap.get("boot_id") or 0):
            raise http.Rejected("USB links do not share one boot")
        return boot
    try:
        for path in day_ports.values(): await hub.add_usb(path)
        deadline=asyncio.get_running_loop().time()+5
        while True:
            try: boot=pair_boot(); break
            except http.Rejected:
                if asyncio.get_running_loop().time()>=deadline: raise
                await asyncio.sleep(.1)
        async def require_boot():
            receipt=await asyncio.wait_for(hub.status(args.device_id),1.5)
            http.require_live_status(receipt,pair_boot(),boot,elf)
        async def rpc(payload):
            try:
                return await asyncio.wait_for(hub.rpc(args.device_id,http.SERVICE,http.METHOD,
                    payload,deadline_ms=1000),1.5)
            except DeviceError as e:
                if e.code==0x103:
                    raise http.Rejected("paired key, local consent or current state refused") from e
                raise
        await require_boot()
        yield boot,require_boot,rpc
    finally:
        await hub.close()


async def verify_and_open(rpc, require_boot, boot, sign):
    # Translate only the original bridge's fixed, typed Install dispatch.
    # There is no caller-controlled command, challenge, target or signature.
    async def authenticated(payload):
        if payload==b"\x01": return await rpc(payload)
        if len(payload)!=http.SUBMIT.size: raise http.Rejected("unexpected submission")
        schema,action,reserved,selected,rev=http.SUBMIT.unpack(payload)
        if (schema,action,reserved,selected)!=(1,http.ACTION,0,boot):
            raise http.Rejected("not the fixed USB Install action")
        nonce=await rpc(CHALLENGE)
        if (type(nonce) is not bytes or len(nonce)!=TOKEN or int.from_bytes(nonce[:8],"little")!=boot or
            int.from_bytes(nonce[8:12],"little")==0 or int.from_bytes(nonce[12:16],"little")!=rev):
            raise http.Rejected("challenge boot, session or revision does not match")
        answer=await asyncio.to_thread(sign,nonce)
        if type(answer) is not bytes or len(answer)!=SIG: raise http.Rejected("invalid paired signature")
        await require_boot()
        return await rpc(PROOF+nonce+answer)
    return await http.open_catalog(authenticated,require_boot,boot)


async def return_key():
    # Wait for the operator only in the foreground established USB session.
    if not sys.stdin.isatty(): raise http.Rejected("local foreground terminal required for enrollment")
    loop=asyncio.get_running_loop()
    fd=sys.stdin.fileno()
    got=loop.create_future()
    def read_one():
        if not got.done(): got.set_result(os.read(fd,256))
    loop.add_reader(fd,read_one)
    try:
        if await asyncio.wait_for(got,120) not in (b"\n",b"\r\n"):
            raise http.Rejected("pairing cancelled")
    finally: loop.remove_reader(fd)


async def run(args):
    async with device(args) as (boot,require,rpc):
        identity=await asyncio.to_thread(Identity(args.key_tool,args.identity).load,args.mode=="pair")
        mark,code=fingerprint(identity.public)
        state=await rpc(PAIR_STATE+mark)
        if args.mode=="pair":
            if state==b"\x02":
                print("This Mac is already paired to the selected device.")
                return
            print(f"Compare exactly: {code}",flush=True)
            print("On Loom: Settings → Pair Mac for Install. When the prompt opens, press Return here.",flush=True)
            await return_key()
            await require()
            if await rpc(PAIR+identity.public)!=b"\x01":
                raise http.Rejected("no accepted pairing request")
            print("On Loom, press Check. Compare all three groups before tapping Trust Mac.",flush=True)
            end=asyncio.get_running_loop().time()+120
            while asyncio.get_running_loop().time()<end:
                await require()
                state=await rpc(PAIR_STATE+mark)
                if state==b"\x02":
                    print("Paired. Future Install-catalog requests from this Mac do not need a tap.")
                    return
                if state!=b"\x01": raise http.Rejected("pairing expired or cancelled")
                await asyncio.sleep(.6)
            raise http.Rejected("pairing timed out")
        if state!=b"\x02":
            raise http.Rejected("the selected Loom has not trusted this Mac")
        loop=asyncio.get_running_loop()
        def action():
            f=asyncio.run_coroutine_threadsafe(verify_and_open(rpc,require,boot,identity.sign),loop)
            try: return f.result(timeout=10)
            except TimeoutError:
                f.cancel()
                raise http.Unknown("result unknown; do not retry")
        await asyncio.to_thread(local_server,http.OneShot(action),args.port)


def local_server(guard, port):
    # Same local-only bearer and exact request checks as 560/562, different device gate.
    import tempfile
    with tempfile.TemporaryDirectory(prefix="loom-paired-") as d,http.LoopbackServer(port,guard) as srv:
        key=Path(d)/"bearer"
        fd=os.open(key,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,"w") as out: out.write(guard.bearer+"\n")
        print(f"Local only: http://{http.ADDRESS}:{srv.server_port}{http.PATH}; private token file {key}",flush=True)
        print("Previously paired Mac. Send just one authenticated empty POST; no tap needed.",flush=True)
        while not guard.used and guard.clock()<guard.expires: srv.handle_request()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("pair","serve"))
    p.add_argument("--build-receipt",type=Path,required=True)
    p.add_argument("--key-tool",type=Path,required=True)
    p.add_argument("--device-id",required=True)
    p.add_argument("--control",required=True)
    p.add_argument("--data",required=True)
    p.add_argument("--port",type=int,default=0)
    a=p.parse_args()
    if (not re.fullmatch(r"4553502d495249530100[0-9a-f]{12}",a.device_id)
        or not 0<=a.port<=65535 or a.control==a.data
        or any(not re.fullmatch(r"/dev/cu\.usbmodem[A-Za-z0-9]+",port) for port in (a.control,a.data))):
        p.error("selected board and exact control/data USB serial paths required")
    a.key_tool=a.key_tool.resolve(strict=True)
    # The caller supplies the locally compiled, trusted helper; never download a binary.
    a.identity=Path.home()/"Library/Application Support/Loom USB Identity"/(a.device_id+".wrapped")
    try: asyncio.run(run(a))
    except (http.Rejected,ValueError,OSError,TimeoutError) as exc:
        sys.exit(str(exc))

if __name__=="__main__": main()
