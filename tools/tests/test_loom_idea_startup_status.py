import base64
import hashlib
import struct
import unittest

from loom_idea_startup_status import correlate


DEVICE = "1b" * 16
ELF = "ec" * 32
NEW_BOOT = 0xfedcba9876543210


def status(**changes):
    return {"device_id": DEVICE, "boot_id": NEW_BOOT, "mode": "develop",
            "stale": False, "firmware_mode": "normal", "firmware_sha256": ELF,
            "uptime_us": 999999, **changes}


def rpc(version=1, state=1, reserved=0, boot=NEW_BOOT, tick=750):
    body = struct.pack("<BBHQQ", version, state, reserved, boot, tick)
    return {
        "operation": {
            "action": "rpc.raw", "status": "succeeded", "device_id": DEVICE,
            "params": {"service_id": 0x4c53, "method_id": 1, "request_bytes": 0,
                       "request_sha256": hashlib.sha256(b"").hexdigest()},
            "result": {"bytes": 20, "sha256": hashlib.sha256(body).hexdigest()},
        },
        "response_bytes": 20,
        "payload_base64": base64.b64encode(body).decode(),
    }


class LauncherStartupStatusTests(unittest.TestCase):
    def setUp(self):
        self.before = status(boot_id=7, firmware_mode="recovery")

    def test_exact_boot_and_candidate_are_observation_only(self):
        self.assertEqual(
            correlate(self.before, rpc(), status(boot_id_text=str(NEW_BOOT)), ELF),
            {"launcher_startup_observed": True, "candidate_elf_sha256": ELF,
             "ota_acceptance_verified": False, "deployment_ready": False},
        )

    def test_stale_wrong_device_wrong_firmware_and_old_boot(self):
        for after in (
            status(stale=True), status(device_id="ff"*16), status(boot_id=7),
            status(firmware_sha256="ab"*32), status(firmware_mode="recovery"),
            status(boot_id_text=str(NEW_BOOT + 1)), status(uptime_us=True),
        ):
            with self.subTest(after=after), self.assertRaises(ValueError):
                correlate(self.before, rpc(), after, ELF)

    def test_snapshot_must_be_observed_and_in_the_current_uptime(self):
        for response in (rpc(boot=7), rpc(state=0, tick=0), rpc(state=2, tick=0),
                         rpc(state=9), rpc(tick=0), rpc(tick=1000), rpc(version=2), rpc(reserved=1)):
            with self.subTest(response=response), self.assertRaises(ValueError):
                correlate(self.before, response, status(), ELF)

    def test_reject_wrong_operation_and_nonempty_request(self):
        for attr, value in (("service_id", 0x4c48), ("method_id", True), ("request_bytes", 1),
                            ("request_sha256", "aa"*32)):
            response = rpc()
            response["operation"]["params"][attr] = value
            with self.assertRaises(ValueError):
                correlate(self.before, response, status(), ELF)
        for attr, value in (("action", "firmware.ota"), ("device_id", "ff"*16), ("status", "failed")):
            response = rpc()
            response["operation"][attr] = value
            with self.assertRaises(ValueError):
                correlate(self.before, response, status(), ELF)

    def test_reject_reused_or_tampered_rpc_result(self):
        response = rpc()
        response["operation"]["result"]["sha256"] = "be"*32
        for bad in (response, {**rpc(), "idempotent_reuse": True},
                    {**rpc(), "response_bytes": 19}, {**rpc(), "payload_base64": "!"*28}):
            with self.assertRaises(ValueError):
                correlate(self.before, bad, status(), ELF)


if __name__ == "__main__":
    unittest.main()
