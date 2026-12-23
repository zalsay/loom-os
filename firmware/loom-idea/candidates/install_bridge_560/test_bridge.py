import asyncio
from http.client import HTTPConnection
from pathlib import Path
import shutil
import tempfile
import threading
import unittest
from unittest.mock import AsyncMock
import bridge as b


class Build(unittest.TestCase):
    RECORDS = (b.PROJECT.parents[1] / "copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录")
    RECEIPTS = {
        "560": RECORDS / "2026-12-18-ep04-idea-560-install-bridge-candidate/RESULT.json",
        "562": RECORDS / "2026-12-18-ep04-idea-562-launcher-install-candidate/RESULT.json",
    }

    def test_two_exact_sealed_builds(self):
        for build, receipt in self.RECEIPTS.items():
            self.assertEqual(b.sealed_build(receipt), (build, b.SEALED_BUILDS[build][3]))

    def test_mutated_receipt_never_opens_transport(self):
        with tempfile.TemporaryDirectory() as tmp:
            changed = Path(tmp) / "RESULT.json"
            changed.write_bytes(self.RECEIPTS["562"].read_bytes().replace(b'"562"', b'"563"'))
            with self.assertRaises(ValueError):
                b.sealed_build(changed)

    def test_missing_substituted_or_modified_image_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            receipt = Path(tmp) / "RESULT.json"
            shutil.copyfile(self.RECEIPTS["562"], receipt)
            image = receipt.with_name("loom-idea-562-main-app.bin")
            with self.assertRaises(ValueError):
                b.sealed_build(receipt)
            shutil.copyfile(self.RECEIPTS["560"].with_name("loom-idea-560-main-app.bin"), image)
            with self.assertRaises(ValueError):
                b.sealed_build(receipt)
            exact = self.RECEIPTS["562"].with_name(image.name).read_bytes()
            image.write_bytes(bytes([exact[0] ^ 1]) + exact[1:])
            with self.assertRaises(ValueError):
                b.sealed_build(receipt)

    def test_cross_build_boot_recovery_and_crash_refused(self):
        elf = [b.SEALED_BUILDS[build][3] for build in ("560", "562")]
        status = dict(boot_id=63, firmware_sha256=elf[1], firmware_mode="normal", crash_count=0)
        b.require_live_status(status, 63, 63, elf[1])
        for row, pair, selected in [(status, 63, elf[0]), (status, 62, elf[1]),
                                     ({**status, "boot_id":64}, 63, elf[1]),
                                     ({**status, "firmware_mode":"recovery"}, 63, elf[1]),
                                     ({**status, "crash_count":1}, 63, elf[1])]:
            with self.assertRaises(b.Rejected):
                b.require_live_status(row, pair, 63, selected)


class HTTP(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.guard = b.OneShot(lambda: self.calls.append("catalog"))
        self.server = b.LoopbackServer(0,self.guard)
        self.worker = threading.Thread(target=self.server.serve_forever,kwargs={"poll_interval":.03},daemon=True)
        self.worker.start()
        self.host = f"127.0.0.1:{self.server.server_port}"
        self.header = {"Host":self.host,"Authorization":"Bearer "+self.guard.bearer}

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.worker.join(timeout=1)

    def request(self, *, path=b.PATH, method="POST", headers=None, body=None):
        conn=HTTPConnection("127.0.0.1",self.server.server_port,timeout=2)
        try:
            conn.request(method,path,body,self.header if headers is None else headers)
            resp=conn.getresponse()
            resp.read()
            return resp.status
        finally:
            conn.close()

    def test_only_one_authorized_request(self):
        self.assertEqual(self.request(headers={"Host":self.host}),401)
        self.assertEqual(self.request(headers={**self.header,"Authorization":"Bearer invalid"}),401)
        self.assertEqual(self.request(headers={**self.header,"Authorization":"Bearer á"}),401)
        self.assertEqual(self.calls,[])
        self.assertEqual(self.request(),200)
        self.assertEqual(self.request(),409)
        self.assertEqual(self.calls,["catalog"])

    def test_rejects_other_network_context_and_routes(self):
        self.assertEqual(self.server.server_address[0],"127.0.0.1")
        self.assertEqual(self.request(headers={**self.header,"Host":"rebound.example"}),403)
        self.assertEqual(self.request(headers={**self.header,"Origin":"http://example.invalid"}),403)
        self.assertEqual(self.request(method="OPTIONS"),405)
        self.assertEqual(self.request(method="GET"),405)
        self.assertEqual(self.request(path="/v1/loom/install"),404)
        self.assertEqual(self.request(path=b.PATH+"?target=other"),404)
        self.assertEqual(self.request(body=b'{"x":1}'),400)
        self.assertEqual(self.request(headers={**self.header,"Transfer-Encoding":"chunked"}),400)
        self.assertEqual(self.calls,[])

    def test_timeout_is_not_retried(self):
        def operation():
            self.calls.append("catalog")
            raise TimeoutError()
        self.guard.action = operation
        self.assertEqual(self.request(),503)
        self.assertEqual(self.request(),409)
        self.assertEqual(self.calls,["catalog"])

    def test_expired_refused_even_with_valid_token(self):
        self.guard.expires = self.guard.clock()-1
        self.assertEqual(self.request(),409)
        self.assertEqual(self.calls,[])

    def test_local_refusal_not_retried(self):
        def operation():
            self.calls.append("catalog")
            raise b.Rejected()
        self.guard.action=operation
        self.assertEqual(self.request(),409)
        self.assertEqual(self.request(),409)
        self.assertEqual(self.calls,["catalog"])


class RPC(unittest.IsolatedAsyncioTestCase):
    async def test_positive_bound_ticket(self):
        replies=[b.REPLY.pack(1,1,0,0,63,29,10,0),b.REPLY.pack(1,1,1,5,63,30,11,0),
                 b.REPLY.pack(1,1,3,5,63,30,11,0)]
        rpc=AsyncMock(side_effect=replies)
        await b.open_catalog(rpc,AsyncMock(),63)
        self.assertEqual([x.args[0] for x in rpc.await_args_list],
            [b"\x01",b.SUBMIT.pack(1,b.ACTION,0,63,29),b"\x01"])

    async def test_refuses_wrong_boot_or_wrong_view_before_submit(self):
        for view,boot in [(1,62),(6,63)]:
            rpc=AsyncMock(return_value=b.REPLY.pack(1,view,0,0,boot,29,10,0))
            with self.assertRaises((b.Unknown,b.Rejected)):
                await b.open_catalog(rpc,AsyncMock(),63)
            rpc.assert_awaited_once_with(b"\x01")

    async def test_rejects_ticket_change(self):
        rpc=AsyncMock(side_effect=[b.REPLY.pack(1,1,0,0,63,29,10,0),
            b.REPLY.pack(1,1,1,5,63,30,11,0),b.REPLY.pack(1,1,3,5,63,30,12,0)])
        with self.assertRaises(b.Unknown):
            await b.open_catalog(rpc,AsyncMock(),63)
        self.assertEqual(sum(len(x.args[0])>1 for x in rpc.await_args_list),1)


if __name__=="__main__": unittest.main(verbosity=2)
