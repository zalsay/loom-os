import base64
import hashlib
import struct
import unittest

from loom_idea_diagnostic_status import correlate, decode_rpc


DEVICE = "1b" * 16
ELF = "01ed826b5ee6888a854fe90e5ce23955c16071ddb859186a9ebfba66068f66fb"
BOOT = 0xFEDCBA9876543210


def receipt(state=2, result=0, generation=0x01020304, ticket=BOOT,
            *, read_code=0, version=1):
    body = bytes((read_code, version, state, result)) + struct.pack("<IQ", generation, ticket)
    return {
        "operation": {
            "action": "rpc.raw",
            "status": "succeeded",
            "device_id": DEVICE,
            "params": {
                "service_id": 0x4C4F,
                "method_id": 5,
                "request_bytes": 0,
                "request_sha256": hashlib.sha256(b"").hexdigest(),
            },
            "result": {"bytes": 16, "sha256": hashlib.sha256(body).hexdigest()},
        },
        "response_bytes": 16,
        "payload_base64": base64.b64encode(body).decode(),
    }


def status(**changes):
    return {"device_id": DEVICE, "boot_id": BOOT, "mode": "develop", "stale": False,
            "firmware_mode": "normal", "firmware_sha256": ELF, "uptime_us": 100, **changes}


class DiagnosticStatusTests(unittest.TestCase):
    def test_exact_complete_wire_receipt(self):
        self.assertEqual(
            decode_rpc(receipt(), DEVICE),
            {
                "read_result": "ok",
                "diagnostic_state": "complete",
                "diagnostic_result_code": 0,
                "diagnostic_success": True,
                "generation": 0x01020304,
                "ticket": str(BOOT),
            },
        )

    def test_incomplete_read_is_accepted_but_not_success(self):
        for state, name, code in ((1, "initializing", 4), (3, "failed", 6), (4, "timeout", 5)):
            with self.subTest(state=state):
                result = decode_rpc(receipt(state, code, 0, 0), DEVICE)
                self.assertEqual(result["read_result"], "ok")
                self.assertEqual(result["diagnostic_state"], name)
                self.assertEqual(result["diagnostic_result_code"], code)
                self.assertIsNone(result["ticket"])
                self.assertFalse(result["diagnostic_success"])

    def test_reject_wrong_method_or_nonempty_request(self):
        for field, value in (("service_id", 0x4C53), ("method_id", 4), ("request_bytes", 1),
                             ("request_bytes", False), ("request_sha256", "aa" * 32)):
            item = receipt()
            item["operation"]["params"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                decode_rpc(item, DEVICE)

    def test_reject_reused_or_tampered_receipt(self):
        for item in (
            {**receipt(), "idempotent_reuse": True},
            {**receipt(), "response_bytes": 15},
            {**receipt(), "payload_base64": "!" * 24},
        ):
            with self.assertRaises(ValueError):
                decode_rpc(item, DEVICE)
        item = receipt()
        item["operation"]["result"]["sha256"] = "aa" * 32
        with self.assertRaises(ValueError):
            decode_rpc(item, DEVICE)

    def test_reject_invalid_complete_receipt(self):
        for kwargs in (
            {"result": 1},
            {"generation": 0},
            {"ticket": 0},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                decode_rpc(receipt(**kwargs), DEVICE)

    def test_reject_counter_on_incomplete_status(self):
        with self.assertRaises(ValueError):
            decode_rpc(receipt(state=3, result=6, generation=1, ticket=0), DEVICE)

    def test_reject_read_error_unknown_schema_and_internal_state(self):
        for fields in ({"read_code": 1}, {"version": 2}, {"state": 5}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                decode_rpc(receipt(**fields), DEVICE)

    def test_status_samples_corroborate_without_panel_or_ota_approval(self):
        baseline = status(boot_id=7, firmware_mode="recovery", app_version="0.4.1")
        result = correlate(baseline, status(), receipt(), status(uptime_us=200, boot_id_text=str(BOOT)))
        self.assertTrue(result["identity_matched_in_status_samples"])
        self.assertTrue(result["diagnostic_success"])
        for field in ("physical_panel_verified", "ota_acceptance_verified",
                      "deployment_ready", "runtime_ready"):
            self.assertIs(result[field], False)

    def test_reject_stale_status_wrong_elf_wrong_board_or_changed_boot(self):
        baseline = status(boot_id=7, firmware_mode="recovery", app_version="0.4.1")
        for post in (
            status(stale=True), status(boot_id=8), status(device_id="2a" * 16),
            status(uptime_us=50), status(boot_id_text=str(BOOT + 1)),
            status(firmware_sha256=ELF[:32]), status(firmware_mode="recovery"),
        ):
            with self.subTest(post=post), self.assertRaises(ValueError):
                correlate(baseline, status(), receipt(), post)
        with self.assertRaises(ValueError):
            correlate(baseline, status(boot_id=7), receipt(), status(boot_id=7))
        item = receipt()
        item["operation"]["device_id"] = "2a" * 16
        with self.assertRaises(ValueError):
            correlate(baseline, status(), item, status())


if __name__ == "__main__":
    unittest.main()
