import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
ROOT = Path(__file__).resolve().parents[1]

@unittest.skipUnless(os.name == "nt", "Windows setup helper")
class GmailSetupTests(unittest.TestCase):
    def run_setup(self, folder, *args):
        return subprocess.run(["powershell.exe", "-NoProfile", "-File", str(ROOT / "scripts/configure-gmail.ps1"), "-LabPath", str(folder), *args], capture_output=True, text=True, timeout=20)

    def test_setup_preserves_other_settings_and_never_prints_secret(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / ".config/opencode/opencode.jsonc"
            path.parent.mkdir(parents=True)
            original = {"theme": "existing", "mcp": {"servers": {"other": {"type": "remote", "url": "https://example.invalid/mcp"}}}}
            path.write_text(json.dumps(original))
            client = root / "client.json"
            client.write_text(json.dumps({"web": {"client_id": "synthetic-client", "client_secret": "synthetic-secret-do-not-print", "redirect_uris": ["http://127.0.0.1:19876/callback"]}}))
            result = self.run_setup(root, "-OAuthClientPath", str(client))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertNotIn("synthetic-secret-do-not-print", result.stdout + result.stderr)
            after = json.loads(path.read_text())
            self.assertEqual(after["theme"], original["theme"])
            self.assertEqual(after["mcp"]["servers"]["other"], original["mcp"]["servers"]["other"])
            gmail = after["mcp"]["servers"]["gmail"]
            self.assertFalse(gmail["disabled"])
            self.assertFalse(gmail["codemode"])
            self.assertNotIn("gmail.modify", gmail["oauth"]["scope"])
            self.assertEqual(gmail["oauth"]["client_secret"], "synthetic-secret-do-not-print")

    def test_mark_read_opt_in_scope(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            client = root / "client.json"
            client.write_text(json.dumps({"web": {"client_id": "fake", "client_secret": "fake-secret", "redirect_uris": ["http://127.0.0.1:19876/callback"]}}))
            result = self.run_setup(root, "-OAuthClientPath", str(client), "-AllowMarkRead")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            config = json.loads((root / ".config/opencode/opencode.jsonc").read_text())
            scope = config["mcp"]["servers"]["gmail"]["oauth"]["scope"]
            self.assertIn("https://www.googleapis.com/auth/gmail.modify", scope.split())
            self.assertNotIn("fake-secret", result.stdout + result.stderr)

    def test_invalid_redirect_does_not_change_existing_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / ".config/opencode/opencode.jsonc"
            path.parent.mkdir(parents=True)
            path.write_text('{"theme":"unchanged"}')
            before = path.read_bytes()
            client = root / "client.json"
            client.write_text(json.dumps({"web": {"client_id": "fake", "client_secret": "fake-secret", "redirect_uris": ["http://example.invalid/callback"]}}))
            result = self.run_setup(root, "-OAuthClientPath", str(client))
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(path.read_bytes(), before)

    def test_prepare_is_disconnected_and_refuses_to_replace_existing_gmail(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            result = self.run_setup(root, "-PrepareOnly")
            self.assertEqual(result.returncode, 0, result.stderr)
            path = root / ".config/opencode/opencode.jsonc"
            before = path.read_bytes()
            self.assertTrue(json.loads(path.read_text())["mcp"]["servers"]["gmail"]["disabled"])
            self.assertNotEqual(self.run_setup(root, "-PrepareOnly").returncode, 0)
            self.assertEqual(path.read_bytes(), before)
