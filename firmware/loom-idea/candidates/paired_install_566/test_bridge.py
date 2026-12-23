"""Pure host checks: exact receipt and local signed-envelope contract."""
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock
import paired_bridge as b

REC=(b.CAND.parents[3]/"copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录"
     /"2026-12-18-ep04-idea-566-paired-readonly-boot-candidate/RESULT.json")

def state(boot=712,rev=39,ticket=7,outcome=0,action=0,view=1):
    return b.http.REPLY.pack(1,view,outcome,action,boot,rev,ticket,0)

def nonce(boot=712,rev=39,session=17):
    return (boot.to_bytes(8,"little")+session.to_bytes(4,"little")+rev.to_bytes(4,"little")
            +sha256(b"offline test material").digest())

class Protocol(unittest.IsolatedAsyncioTestCase):
    async def test_only_one_fixed_proof_after_eligible_reply(self):
        t=nonce()
        rpc=AsyncMock(side_effect=[state(),t,state(rev=40,ticket=8,outcome=1,action=5),
                                   state(rev=40,ticket=8,outcome=3,action=5)])
        sign=Mock(return_value=b"s"*64)
        await b.verify_and_open(rpc,AsyncMock(),712,sign)
        sign.assert_called_once_with(t)
        self.assertEqual([c.args[0] for c in rpc.await_args_list],
                         [b"\x01",b.CHALLENGE,b.PROOF+t+b"s"*64,b"\x01"])

    async def test_never_sign_wrong_boot_revision_session_or_size(self):
        for t in (nonce(boot=713),nonce(rev=40),nonce(session=0),b"short"):
            rpc=AsyncMock(side_effect=[state(),t])
            sign=Mock(return_value=b"s"*64)
            with self.assertRaises(b.http.Rejected):
                await b.verify_and_open(rpc,AsyncMock(),712,sign)
            sign.assert_not_called()
            self.assertEqual(rpc.await_count,2)

    async def test_running_or_uncertain_no_commands(self):
        rpc=AsyncMock(return_value=state(view=2))
        sign=Mock(return_value=b"s"*64)
        with self.assertRaises(b.http.Rejected):
            await b.verify_and_open(rpc,AsyncMock(),712,sign)
        rpc.assert_awaited_once_with(b"\x01")
        sign.assert_not_called()
        rpc=AsyncMock(side_effect=[state(),nonce(),TimeoutError()])
        with self.assertRaises(b.http.Unknown):
            await b.verify_and_open(rpc,AsyncMock(),712,sign)
        self.assertEqual(rpc.await_count,3)

    async def test_live_identity_must_not_change_before_proof(self):
        rpc=AsyncMock(side_effect=[state(),nonce()])
        require=AsyncMock(side_effect=[None,b.http.Rejected()])
        with self.assertRaises(b.http.Rejected):
            await b.verify_and_open(rpc,require,712,Mock(return_value=b"s"*64))
        self.assertEqual(rpc.await_count,2)

class Files(unittest.TestCase):
    def test_exact_566_only(self):
        self.assertEqual(b.sealed(REC),b.ELF_SHA)
        wrong=REC.parent.with_name("2026-12-18-ep04-idea-562-launcher-install-candidate")/"RESULT.json"
        with self.assertRaises(ValueError): b.sealed(wrong)

    def test_changed_receipt_or_image(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"RESULT.json"
            p.write_bytes(REC.read_bytes()+b" ")
            with self.assertRaises(ValueError): b.sealed(p)
            p.write_bytes(REC.read_bytes())
            only_image=p.with_name("loom-idea-566-main-app.bin")
            with self.assertRaises(ValueError): b.sealed(p)
            image=REC.with_name(only_image.name).read_bytes()
            only_image.write_bytes(bytes([image[0]^1])+image[1:])
            with self.assertRaises(ValueError): b.sealed(p)

    def test_wrapper_permissions_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            shape=Path(d)/"app"; key=shape/"id.wrapped"
            pub=b"\x04"+b"\x77"*64
            tool=b.Identity("/dev/null",key)
            tool.invoke=Mock(side_effect=[pub+b"wrapped",pub])
            tool.load(create=True)
            self.assertEqual(key.stat().st_mode&0o777,0o600)
            self.assertEqual(key.read_bytes(),b"wrapped")
            same=b.Identity("/dev/null",key)
            same.invoke=Mock(return_value=pub)
            same.load(create=True)
            same.invoke.assert_called_once_with("public",b"wrapped")
            key.chmod(0o644)
            with self.assertRaises(ValueError): same.load()
            key.unlink(); key.symlink_to("/dev/null")
            with self.assertRaises(OSError): same.load()

if __name__=="__main__": unittest.main(verbosity=2)
