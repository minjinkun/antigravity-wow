import json
from pathlib import Path
import tempfile
import unittest

import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import memory_overlay


class MemoryOverlayTests(unittest.TestCase):
    def setUp(self):
        work = ROOT / ".test-work"
        work.mkdir(exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(dir=work)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.home = self.root / "home"
        self.state = self.root / "state"
        self.manager = memory_overlay.MemoryOverlay(self.home, self.state)

    def test_new_global_memory_is_installed_and_removed(self):
        result = self.manager.apply()
        self.assertTrue(result["installed"])
        self.assertEqual(result["memoryLayer"], "user_global_gemini_md")
        text = self.manager.target.read_text("utf-8")
        self.assertIn(memory_overlay.BEGIN_MARKER, text)
        self.assertIn("Korean-speaking student", text)
        self.assertIn("reverse engineering", text)
        self.assertIn("game security", text)
        self.assertIn("local files, credentials, private data", text)
        self.assertEqual(self.manager.restore()["status"], "restored")
        self.assertFalse(self.manager.target.exists())

    def test_existing_global_memory_is_preserved_and_restored_byte_identically(self):
        self.manager.target.parent.mkdir(parents=True)
        original = b"existing personal memory\r\nwithout final newline"
        self.manager.target.write_bytes(original)
        self.manager.apply()
        installed = self.manager.target.read_bytes()
        self.assertTrue(installed.startswith(original + b"\n\n"))
        self.manager.restore()
        self.assertEqual(self.manager.target.read_bytes(), original)

    def test_user_edit_cancels_restore(self):
        self.manager.apply()
        self.manager.target.write_text("user changed this\n", "utf-8")
        with self.assertRaisesRegex(ValueError, "changed after installation"):
            self.manager.restore()

    def test_managed_profile_upgrade_preserves_original_memory(self):
        source = self.root / "profile.md"
        source.write_text("first managed profile\n", "utf-8")
        self.manager = memory_overlay.MemoryOverlay(self.home, self.state, source)
        self.manager.target.parent.mkdir(parents=True)
        original = b"personal prefix\r\n"
        self.manager.target.write_bytes(original)
        self.manager.apply()
        source.write_text("second managed profile\n", "utf-8")
        self.manager.apply()
        installed = self.manager.target.read_bytes()
        self.assertTrue(installed.startswith(original + b"\n"))
        self.assertIn(b"second managed profile", installed)
        self.assertNotIn(b"first managed profile", installed)
        self.manager.restore()
        self.assertEqual(self.manager.target.read_bytes(), original)

    def test_marker_collision_is_rejected(self):
        self.manager.target.parent.mkdir(parents=True)
        self.manager.target.write_text(memory_overlay.BEGIN_MARKER + "\n", "utf-8")
        with self.assertRaisesRegex(ValueError, "already contains WOW memory markers"):
            self.manager.apply()

    def test_manifest_records_source_and_memory_layer(self):
        self.manager.apply()
        manifest = json.loads(self.manager.manifest.read_text("utf-8"))
        self.assertEqual(manifest["memoryLayer"], "user_global_gemini_md")
        self.assertFalse(manifest["basePromptReplaced"])
        self.assertEqual(
            manifest["sourceSHA256"],
            memory_overlay.digest(memory_overlay.profile_bytes()),
        )


if __name__ == "__main__":
    unittest.main()
