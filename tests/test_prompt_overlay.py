import json
from pathlib import Path
import tempfile
import unittest

import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import prompt_overlay


class PromptOverlayTests(unittest.TestCase):
    def setUp(self):
        work = ROOT / ".test-work"
        work.mkdir(exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(dir=work)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.home = self.root / "home"
        self.state = self.root / "state"
        self.manager = prompt_overlay.PromptOverlay(self.home, self.state)

    def test_new_rule_is_additive_and_restore_removes_it(self):
        result = self.manager.apply()
        self.assertEqual(result["status"], "installed")
        self.assertTrue(result["installed"])
        self.assertFalse(result["basePromptReplaced"])
        text = self.manager.target.read_text("utf-8")
        self.assertTrue(text.startswith("---\ntrigger: always_on\n"))
        self.assertIn("# Security engineering assistance", text)
        self.assertIn("Preserve the user's local data", text)
        self.assertEqual(self.manager.apply()["status"], "installed")
        self.assertEqual(self.manager.restore()["status"], "restored")
        self.assertFalse(self.manager.target.exists())
        self.assertEqual(self.manager.restore()["status"], "already_original")

    def test_existing_rule_is_restored_byte_identically(self):
        self.manager.target.parent.mkdir(parents=True)
        original = b"existing personal rule\r\n"
        self.manager.target.write_bytes(original)
        self.manager.apply()
        self.assertNotEqual(self.manager.target.read_bytes(), original)
        self.manager.restore()
        self.assertEqual(self.manager.target.read_bytes(), original)

    def test_user_edit_cancels_restore(self):
        self.manager.apply()
        self.manager.target.write_text("user changed this\n", "utf-8")
        with self.assertRaisesRegex(ValueError, "changed after installation"):
            self.manager.restore()
        self.assertEqual(self.manager.target.read_text("utf-8"), "user changed this\n")

    def test_corrupted_backup_cancels_restore(self):
        self.manager.target.parent.mkdir(parents=True)
        self.manager.target.write_text("original\n", "utf-8")
        self.manager.apply()
        self.manager.backup.write_bytes(b"damaged")
        with self.assertRaisesRegex(ValueError, "backup hash mismatch"):
            self.manager.restore()

    def test_manifest_records_no_base_prompt_replacement(self):
        self.manager.apply()
        manifest = json.loads(self.manager.manifest.read_text("utf-8"))
        self.assertFalse(manifest["basePromptReplaced"])
        self.assertEqual(manifest["installedSHA256"], prompt_overlay.digest(prompt_overlay.overlay_bytes()))


if __name__ == "__main__":
    unittest.main()
