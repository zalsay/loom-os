import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("loom_pair", Path(__file__).parents[1] / "loom_pair.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class PairClientTest(unittest.TestCase):
    def test_endpoint(self):
        self.assertEqual(module.endpoint("http://10.0.0.129"), "http://10.0.0.129/api/lua/loom_control/pair")
        for value in ["http://user:pass@10.0.0.129", "http://8.8.8.8", "http://10.0.0.129/x", "http://10.0.0.129?x=y"]:
            with self.assertRaises(ValueError):
                module.endpoint(value)

    def test_exclusive_private_storage(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "credential.json"
            module.save_credential(path, "http://10.0.0.129", "aB09")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                module.save_credential(path, "http://10.0.0.129", "bB09")
            self.assertIn("aB09", path.read_text())

    def test_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            target = Path(root) / "target"
            target.write_text("preserve")
            link = Path(root) / "link"
            link.symlink_to(target)
            with self.assertRaises(FileExistsError):
                module.save_credential(link, "http://10.0.0.129", "aB09")
            self.assertEqual(target.read_text(), "preserve")

    def test_invalid_code_no_request(self):
        with tempfile.TemporaryDirectory() as root, patch.object(module.urllib.request, "build_opener") as build:
            for code in ["123", "12345", "１２３４", 1234]:
                with self.assertRaises(ValueError):
                    module.pair("http://10.0.0.129", code, Path(root) / "new")
            build.assert_not_called()

    def test_no_redirect(self):
        self.assertIsNone(module.NoRedirect().redirect_request(None, None, 302, "", {}, "http://other"))

    def test_rejects_legacy_and_malformed_credentials(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "credential.json"
            for token in ["a" * 64, "abc", "ab!0", "é123", 1234]:
                with self.subTest(token=repr(token)), self.assertRaises(ValueError):
                    module.save_credential(path, "http://10.0.0.129", token)
            self.assertFalse(path.exists())

    def test_pair_saves_without_retry(self):
        from unittest.mock import MagicMock
        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "credential.json"
            response = MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps({"ok": True, "token": "cD09"}).encode()
            opener = MagicMock()
            opener.open.return_value = response
            with patch.object(module.urllib.request, "build_opener", return_value=opener):
                module.pair("http://10.0.0.129", "0007", output)
            opener.open.assert_called_once()
            request = opener.open.call_args.args[0]
            self.assertEqual(json.loads(request.data), {"code": "0007"})
            self.assertNotIn("0007", request.full_url)
            self.assertEqual(json.loads(output.read_text())["token"], "cD09")
            self.assertEqual(output.stat().st_mode & 0o777, 0o600)

    def test_timeout_does_not_retry_or_save(self):
        from unittest.mock import MagicMock
        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "credential.json"
            opener = MagicMock()
            opener.open.side_effect = TimeoutError()
            with patch.object(module.urllib.request, "build_opener", return_value=opener):
                with self.assertRaises(TimeoutError):
                    module.pair("http://10.0.0.129", "0007", output)
            opener.open.assert_called_once()
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
