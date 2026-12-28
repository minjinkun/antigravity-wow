import json
from pathlib import Path
import tempfile
import unittest

import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import agent_overlay


class AgentOverlayTests(unittest.TestCase):
    def setUp(self):
        work = ROOT / ".test-work"
        work.mkdir(exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(dir=work)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.home = self.root / "home"
        self.state = self.root / "state"
        self.manager = agent_overlay.AgentOverlay(self.home, self.state)

    def test_new_agent_excludes_defaults_and_restore_removes_it(self):
        result = self.manager.apply()
        self.assertTrue(result["installed"])
        self.assertTrue(result["defaultComponentsExcluded"])
        text = self.manager.target.read_text("utf-8")
        self.assertIn("name: wow-security", text)
        self.assertIn("mainAgent: true", text)
        self.assertIn("excludeDefaultComponents: true", text)
        self.assertIn("- run_command", text)
        self.assertIn("Preserve the user's local data", text)
        self.assertEqual(self.manager.restore()["status"], "restored")
        self.assertFalse(self.manager.target.exists())

    def test_existing_agent_is_restored_byte_identically(self):
        self.manager.target.parent.mkdir(parents=True)
        original = b"existing custom agent\r\n"
        self.manager.target.write_bytes(original)
        self.manager.apply()
        self.manager.restore()
        self.assertEqual(self.manager.target.read_bytes(), original)

    def test_user_edit_cancels_restore(self):
        self.manager.apply()
        self.manager.target.write_text("user changed this\n", "utf-8")
        with self.assertRaisesRegex(ValueError, "changed after installation"):
            self.manager.restore()

    def test_manifest_records_default_component_exclusion(self):
        self.manager.apply()
        manifest = json.loads(self.manager.manifest.read_text("utf-8"))
        self.assertTrue(manifest["defaultComponentsExcluded"])
        self.assertEqual(
            manifest["installedSHA256"], agent_overlay.digest(agent_overlay.agent_bytes())
        )


if __name__ == "__main__":
    unittest.main()
