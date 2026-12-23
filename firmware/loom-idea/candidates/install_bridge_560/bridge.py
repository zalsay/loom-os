"""Foreground, loopback-only HTTP bridge for one physically armed USB catalog action."""
import argparse
import asyncio
from dataclasses import dataclass
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
import hmac
import json
import os
from pathlib import Path
import re
import secrets
from struct import Struct
import sys
import tempfile
import threading
import time

ADDRESS = "127.0.0.1"
PATH = "/v1/loom/install-catalog/open"
ACTION, SERVICE, METHOD = 5, 0x4c4f, 1
REPLY = Struct("<BBBBQIII")
SUBMIT = Struct("<BBHQI")
CAND = Path(__file__).resolve().parent
PROJECT = CAND.parents[1]
SDK_REV = "f58f4f9e5363f908b17a8e1ea8fdf4dd77561ef1"
SDK = (PROJECT / ".deps" / ("iris-gateway-" + SDK_REV) /
       ("esp-mosaico-utils-" + SDK_REV) / "ESP-Iris/components/esp_iris/tools")
SEALED_BUILDS = {
    "560": ("ac036b00b3051dd31b35473c02987402626c540b4c9cc79e12ffea1ed463547a",
            1787920, "5c3dd44acf851d3db37e626140385e95bf578071ff828c5d7d8f6a2bec506caf",
            "e4dc9cba214168212947a19af1f613777e7ce96cc2f7625e56ae920f75a4cfe3"),
    "562": ("e1f8eebcb15d414d7dc645eabb62eb7e74b8bfd57a06205bef7889c0fc3d8c31",
            1788160, "0eb36ad9ce8682b0fa352d21d168d754fc7ff36c13b1570a35034f0ac3b07810",
            "d157adceed9b9a12d6e4a9152405297e4c987e120508e3cd73aa8f478c925b49"),
}


class Rejected(Exception): pass


class Unknown(Exception): pass


def sealed_build(receipt):
    if receipt.is_symlink() or not receipt.is_file() or receipt.stat().st_size > 4096:
        raise ValueError("expected a sealed candidate 560 or 562 receipt")
    raw = receipt.read_bytes()
    receipt_hash = sha256(raw).hexdigest()
    build = next((key for key, pin in SEALED_BUILDS.items() if pin[0] == receipt_hash), None)
    if build is None:
        raise ValueError("expected a sealed candidate 560 or 562 receipt")
    _, size, image_sha, elf = SEALED_BUILDS[build]
    row = json.loads(raw)
    app = row["app"]
    if (row["candidate"], row["intended_partition"], row["other_partition_artifacts"],
            app["partition"], app["bytes"], app["sha256"], app["embedded_elf_sha256"]) != (
            build, "main_app", False, "main_app", size, image_sha, elf):
        raise ValueError("sealed candidate metadata mismatch")
    image = receipt.with_name(f"loom-idea-{build}-main-app.bin")
    if (image.is_symlink() or not image.is_file() or image.stat().st_size != size
            or sha256(image.read_bytes()).hexdigest() != image_sha):
        raise ValueError("exact main_app image is missing or has changed")
    return build, elf


def require_live_status(status, paired_boot, boot, elf):
    if (paired_boot != boot or int(status.get("boot_id") or 0) != boot
            or status.get("firmware_sha256") != elf or status.get("firmware_mode") != "normal"
            or status.get("crash_count") != 0):
        raise Rejected("candidate identity or boot no longer matches")


@dataclass(frozen=True)
class Status:
    view: int
    outcome: int
    action: int
    boot: int
    revision: int
    ticket: int


def decode(raw, boot):
    if type(raw) is not bytes or len(raw)!=REPLY.size:
        raise Unknown("invalid receipt")
    schema, view, outcome, action, actual_boot, revision, ticket, reserved = REPLY.unpack(raw)
    if schema!=1 or view>7 or outcome>6 or action>ACTION or actual_boot!=boot or reserved:
        raise Unknown("receipt identity or schema changed")
    return Status(view,outcome,action,actual_boot,revision,ticket)


async def open_catalog(rpc, require_boot, boot):
    # At most one submit. Observing failure never resubmits.
    await require_boot()
    before = decode(await rpc(b"\x01"),boot)
    if before.view!=1 or before.outcome in (1,2) or before.ticket>=0xffffffff or before.revision>0xfffffffc:
        raise Rejected("not an idle Loom home")
    try:
        accepted = decode(await rpc(SUBMIT.pack(1,ACTION,0,boot,before.revision)),boot)
    except Rejected:
        raise
    except Exception as exc:
        raise Unknown("submit may have executed") from exc
    if accepted.ticket!=before.ticket+1 or accepted.action!=ACTION or accepted.outcome!=1 or accepted.revision!=before.revision+1:
        raise Unknown("unexpected submit receipt")
    deadline = asyncio.get_running_loop().time()+1.25
    while asyncio.get_running_loop().time()<deadline:
        await require_boot()
        state = decode(await rpc(b"\x01"),boot)
        if state.ticket!=accepted.ticket or state.action!=ACTION:
            raise Unknown("ticket changed before result")
        if state.outcome==3 and state.view==1: return
        if state.outcome in (4,5,6):
            raise Rejected("local state changed or the catalog did not open")
        await asyncio.sleep(0.04)
    raise Unknown("catalog result unavailable")


class OneShot:
    def __init__(self, action, *, max_age=120, clock=time.monotonic):
        if not 0 < max_age <= 180:
            raise ValueError("finite server lifetime required")
        self.action, self.clock = action, clock
        self.expires = clock()+max_age
        self.bearer = secrets.token_urlsafe(32)
        self.used = False
        self.lock = threading.Lock()

    def accept(self, values):
        supplied = values[0] if len(values)==1 else ""
        if len(supplied)>128 or not supplied.isascii() or not hmac.compare_digest(supplied,"Bearer "+self.bearer):
            return 401,"unauthorized"
        with self.lock:
            if self.used or self.clock()>=self.expires:
                return 409,"session_used_or_expired"
            self.used = True
        try:
            self.action()
            return 200,"catalog_opened"
        except Rejected:
            return 409,"local_permission_or_state_refused"
        except Exception:
            return 503,"unknown_do_not_retry"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    server_version = "LoomInstallBridge"
    error_message_format = '{"status":"invalid_request"}'

    def log_message(self, *_): pass

    def send_value(self, code, status):
        out = json.dumps({"status":status},separators=(",",":")).encode()
        self.send_response(code)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(out)))
        self.send_header("Cache-Control","no-store")
        self.send_header("Connection","close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(out)

    def wrong_method(self): self.send_value(405,"post_required")
    do_GET = do_HEAD = do_OPTIONS = do_PUT = do_DELETE = do_PATCH = wrong_method

    def do_POST(self):
        if self.headers.get_all("Host",[]) != [f"{ADDRESS}:{self.server.server_port}"] or self.headers.get_all("Origin"):
            return self.send_value(403,"local_client_only")
        if self.path != PATH:
            return self.send_value(404,"unknown_action")
        if self.headers.get_all("Content-Length",[]) not in ([],["0"]) or self.headers.get_all("Transfer-Encoding"):
            return self.send_value(400,"empty_body_required")
        self.send_value(*self.server.guard.accept(self.headers.get_all("Authorization",[])))


class LoopbackServer(HTTPServer):
    def __init__(self, port, guard):
        self.guard = guard
        super().__init__((ADDRESS,port),Handler)
        self.timeout = 0.25

    def get_request(self):
        sock, address = super().get_request()
        sock.settimeout(2)
        return sock,address


def server_once(guard, port):
    # Token never appears in argv, logs, or the process's inherited environment.
    with tempfile.TemporaryDirectory(prefix="loom-install-") as directory, LoopbackServer(port,guard) as server:
        path = Path(directory)/"bearer"
        fd = os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,"w") as f: f.write(guard.bearer+"\n")
        print(f"Local listener http://{ADDRESS}:{server.server_port}{PATH}; private token file {path}",flush=True)
        print("On Loom: Settings → Allow USB Install (45s). Send one authenticated POST without a body.",flush=True)
        while not guard.used and guard.clock()<guard.expires:
            server.handle_request()


async def serve_real(args):
    build, elf = sealed_build(args.build_receipt)
    sys.path.insert(0,str(SDK))
    from iris_gateway.discovery import resolve_usb_port, usb_endpoint
    from iris_gateway.hub import IrisHub
    from iris_gateway.session import DeviceError

    device = args.device_id
    ports = {"control":args.control,"data":args.data}
    rows = {name:resolve_usb_port(port) for name,port in ports.items()}
    for role,row in rows.items():
        if (not row or row["vid"]!=0x303a or row["pid"]!=0x4002 or row["link_role"]!=role
                or row["product"]!="Loom IDEA compile candidate"
                or row["serial_number"]!=device[-12:] or not row.get("location")):
            raise Rejected("requested USB pair is not the selected Loom development board")
    if rows["control"]["location"].split(":")[0]!=rows["data"]["location"].split(":")[0]:
        raise Rejected("USB ports do not identify one device")

    hub = IrisHub(instance_id=f"loom-idea-{build}-local-install")
    def paired():
        snap = hub.device_snapshot(device) or {}
        c,d = (snap.get(role+"_link") or {} for role in ("control","data"))
        if any(x.get("device_id")!=device for x in (snap,c,d)):
            raise Rejected("USB device identity not admitted")
        if c.get("endpoint")!=usb_endpoint(rows["control"]) or d.get("endpoint")!=usb_endpoint(rows["data"]):
            raise Rejected("USB endpoints changed")
        boot = int(c.get("boot_id") or 0)
        if not boot or boot!=int(d.get("boot_id") or 0) or boot!=int(snap.get("boot_id") or 0):
            raise Rejected("USB links do not share a boot")
        return boot

    try:
        for port in ports.values(): await hub.add_usb(port)
        deadline = asyncio.get_running_loop().time()+5
        while True:
            try:
                boot = paired()
                break
            except Rejected:
                if asyncio.get_running_loop().time()>=deadline: raise
                await asyncio.sleep(.1)
        if args.expected_boot is not None and args.expected_boot != boot:
            raise Rejected("USB boot differs from the selected verification session")

        async def require_boot():
            status = await asyncio.wait_for(hub.status(device),1.5)
            require_live_status(status, paired(), boot, elf)

        async def rpc(payload):
            try:
                return await asyncio.wait_for(hub.rpc(device,SERVICE,METHOD,payload,deadline_ms=1000),1.3)
            except DeviceError as exc:
                if exc.code == 0x103:  # documented ESP_ERR_INVALID_STATE
                    raise Rejected("physical permission or state refused") from exc
                raise

        await require_boot()
        loop = asyncio.get_running_loop()
        def action():
            future = asyncio.run_coroutine_threadsafe(open_catalog(rpc,require_boot,boot),loop)
            try:
                return future.result(timeout=7)
            except TimeoutError:
                future.cancel()
                raise Unknown("request deadline exceeded; do not resubmit")

        await asyncio.to_thread(server_once,OneShot(action),args.port)
    finally:
        await hub.close()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--device-id",required=True)
    p.add_argument("--control",required=True)
    p.add_argument("--data",required=True)
    p.add_argument("--build-receipt",required=True,type=Path)
    p.add_argument("--expected-boot",type=int)
    p.add_argument("--port",type=int,default=0)
    a=p.parse_args()
    if (not re.fullmatch(r"4553502d495249530100[0-9a-f]{12}",a.device_id)
        or not 0<=a.port<=65535 or a.control==a.data
        or (a.expected_boot is not None and not 0<a.expected_boot<2**64)
        or any(not re.fullmatch(r"/dev/cu\.usbmodem[A-Za-z0-9]+",port) for port in (a.control,a.data))):
        p.error("exact Loom USB device and distinct serial paths required")
    asyncio.run(serve_real(a))

if __name__=="__main__": main()
