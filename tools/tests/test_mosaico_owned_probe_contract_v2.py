from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mosaico_owned_probe_contract_v2 as contract

NONCE = "a701c402a092"


def _bytes(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def _valid_report() -> dict:
    unknown = {"state": "unknown", "exists": False, "exists_known": False,
        "return_arity": "unknown", "return_arity_known": False, "return_arity_capped": False,
        "first_return_type": "unknown", "second_return_type": "unknown", "third_return_type": "unknown",
        "third_detail_shape": "unknown", "detail_code": "other"}
    residual = {"state": "not_checked", "exists": False, "exists_known": False,
        "size": 0, "size_known": False, "size_capped": False}
    source = {"state": "not_checked", "type": "unknown", "size": 0, "size_known": False, "size_capped": False}
    return {"schema": 2, "state": "partial", "capabilities": {k: False for k in contract.CAPABILITY_KEYS},
        "source": source, "residual_output": residual, "residual_report": residual.copy(), "missing_probe": unknown}


class Schema2ContractTests(unittest.TestCase):
    def test_sentinels_and_v2_envelopes_are_exact_and_v1_rejected(self):
        for state, classification in (("PENDING", "pending"), ("STARTED", "started")):
            body = (json.dumps({"schema": 2, "nonce": NONCE, "state": state}, sort_keys=True, separators=(",", ":")) + "\n").encode()
            self.assertEqual(contract.classify_result(body, NONCE), {"classification": classification, "nonce": NONCE})
        report = _valid_report()
        completed = {"schema": 2, "nonce": NONCE, "state": "COMPLETED", "result": report}
        self.assertEqual(contract.classify_result(_bytes(completed), NONCE)["classification"], "completed")
        self.assertEqual(contract.classify_result(_bytes({**completed, "schema": 1}), NONCE)["classification"], "unknown")
        v1 = {"schema": 1, "nonce": NONCE, "state": "COMPLETED", "result": report}
        self.assertEqual(contract.classify_result(_bytes(v1), NONCE)["classification"], "unknown")

    def test_arity_nil_slots_and_detail_shape_are_consistent(self):
        r = _valid_report(); m = r["missing_probe"]
        m.update(state="missing", exists=False, exists_known=True, return_arity="3", return_arity_known=True,
            return_arity_capped=False, first_return_type="nil", second_return_type="string", third_return_type="table",
            third_detail_shape="code_known", detail_code="ENOENT")
        self.assertEqual(contract.classify_result(_bytes({"schema": 2, "nonce": NONCE, "state": "COMPLETED", "result": r}), NONCE)["classification"], "completed")
        for changes in (
            {"return_arity_known": False},
            {"third_return_type": "not_returned"},
            {"third_detail_shape": "nil"},
            {"detail_code": "other"},
            {"first_return_type": "unknown"},
            {"third_detail_shape": "unknown"},
            {"first_return_type": "table"},
        ):
            bad = _valid_report(); bad["missing_probe"].update(m); bad["missing_probe"].update(changes)
            envelope = {"schema": 2, "nonce": NONCE, "state": "COMPLETED", "result": bad}
            self.assertEqual(contract.classify_result(_bytes(envelope), NONCE)["classification"], "unknown")

    def test_missing_requires_nil_first_slot_and_known_enoent_table_detail(self):
        for changes in ({"first_return_type": "string"}, {"third_return_type": "string"},
                        {"third_detail_shape": "code_other_string"}, {"detail_code": "EACCES"}):
            r = _valid_report(); r["missing_probe"].update(state="missing", exists=False, exists_known=True,
                return_arity="3", return_arity_known=True, return_arity_capped=False,
                first_return_type="nil", second_return_type="string", third_return_type="table",
                third_detail_shape="code_known", detail_code="ENOENT")
            r["missing_probe"].update(changes)
            self.assertEqual(contract.classify_result(_bytes({"schema": 2, "nonce": NONCE, "state": "COMPLETED", "result": r}), NONCE)["classification"], "unknown")

    def test_unknown_and_exists_contradiction_never_classify_as_missing(self):
        for state, exists, detail in (("unknown", False, "other"), ("inconsistent", True, "ENOENT")):
            r = _valid_report(); r["missing_probe"].update(state=state, exists=exists, exists_known=exists,
                return_arity="3", return_arity_known=True, return_arity_capped=False,
                first_return_type="nil", second_return_type="string", third_return_type="table",
                third_detail_shape="code_known" if detail == "ENOENT" else "code_other_string", detail_code=detail)
            body = _bytes({"schema": 2, "nonce": NONCE, "state": "COMPLETED", "result": r})
            self.assertEqual(contract.classify_result(body, NONCE)["classification"], "completed")
            self.assertNotEqual(r["missing_probe"]["state"], "missing")

    def test_malformed_extra_keys_duplicates_canary_and_oversize_fail_closed(self):
        r = _valid_report(); r["private"] = "PRIVATE_CANARY"
        samples = (_bytes({"schema": 2, "nonce": NONCE, "state": "COMPLETED", "result": r}),
            b'{"schema":2,"schema":2,"nonce":"' + NONCE.encode() + b'","state":"ERROR","code":"probe_failed"}',
            b"x" * (contract.MAX_RESULT_BYTES + 1), b"[" * 1000 + b"]" * 1000)
        for sample in samples:
            result = contract.classify_result(sample, NONCE)
            self.assertEqual(result["classification"], "unknown")
            self.assertNotIn("PRIVATE_CANARY", repr(result))


if __name__ == "__main__":
    unittest.main()
