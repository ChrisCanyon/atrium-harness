import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.name == "nt", "Windows installer")
class InstallTests(unittest.TestCase):
    def install(self, home, *extra):
        return subprocess.run(["powershell.exe", "-NoProfile", "-File", str(ROOT / "scripts/install.ps1"), "-HomePath", str(home), "-Python", sys.executable, *extra], capture_output=True, text=True, timeout=20)

    def test_optional_install_preserves_unmanaged_files_and_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            plugins = home / ".config/opencode/plugins"
            plugins.mkdir(parents=True)
            (plugins / "other.js").write_text("keep")
            (home / "custom").mkdir()
            (home / "custom/harness.json").write_text('{"other":"keep"}')
            result = self.install(home)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual((plugins / "other.js").read_text(), "keep")
            self.assertFalse((plugins / "gmail-read-status.js").exists())
            self.assertIn("export { default }", (plugins / "work-queue.js").read_text())
            self.assertEqual(json.loads((home / "custom/harness.json").read_text())["other"], "keep")

    def test_unknown_existing_plugin_requires_explicit_migration(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            plugins = home / ".config/opencode/plugins"
            plugins.mkdir(parents=True)
            target = plugins / "work-queue.js"
            target.write_text("existing custom implementation")
            self.assertNotEqual(self.install(home).returncode, 0)
            self.assertEqual(target.read_text(), "existing custom implementation")
            result = self.install(home, "-ReplaceLegacy", "-GmailReadStatus")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual((home / "custom/work-queue.js.before-harness").read_text(), "existing custom implementation")
            self.assertTrue((plugins / "gmail-read-status.js").exists())
