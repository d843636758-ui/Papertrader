"""Remote deployment security and configuration regressions."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from papertrader.mcp_server import _bearer_authorized
from papertrader.service import AccountService, make_server


class RemoteConfigurationTests(unittest.TestCase):
    def test_configured_account_token_is_used_only_for_new_account(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.dict(os.environ, {"PAPERTRADER_ACCOUNT_TOKEN": "a" * 64}):
                service = AccountService(folder, sandbox=True)
                self.assertEqual(service.token, "a" * 64)
                service.close()
            with patch.dict(os.environ, {"PAPERTRADER_ACCOUNT_TOKEN": "b" * 64}):
                service = AccountService(folder, sandbox=True)
                self.assertEqual(service.token, "a" * 64)
                service.close()

    def test_short_configured_token_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.dict(os.environ, {"PAPERTRADER_ACCOUNT_TOKEN": "short"}):
                with self.assertRaisesRegex(ValueError, "at least 32"):
                    AccountService(folder, sandbox=True)

    def test_remote_host_origin_and_health(self):
        with tempfile.TemporaryDirectory() as folder:
            service = AccountService(folder, sandbox=True)
            server = make_server(service, 0, allowed_hosts={"paper.example"},
                                 allowed_origins={"https://paper.example"})
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}"
            try:
                request = Request(base + "/healthz", headers={"Host": "paper.example"})
                with urlopen(request) as response:
                    self.assertEqual(json.load(response), {"ok": True})
                request = Request(base + "/api/state", headers={
                    "Host": "paper.example", "Origin": "https://paper.example",
                    "Authorization": "Bearer " + service.token})
                with urlopen(request) as response:
                    self.assertIn("equity", json.load(response))
                bad = Request(base + "/api/state", headers={
                    "Host": "evil.example", "Authorization": "Bearer " + service.token})
                with self.assertRaises(HTTPError) as denied:
                    urlopen(bad)
                self.assertEqual(denied.exception.code, 403)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
                service.close()

    def test_remote_mcp_bearer_comparison(self):
        token = "x" * 64
        self.assertTrue(_bearer_authorized({"authorization": "Bearer " + token}, token))
        self.assertFalse(_bearer_authorized({"authorization": "Bearer wrong"}, token))
        self.assertFalse(_bearer_authorized({}, token))


if __name__ == "__main__":
    unittest.main()
