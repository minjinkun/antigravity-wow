from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import patch


INSTALLED_ASAR = Path(
    "/mnt/c/Users/user/AppData/Local/Programs/antigravity/resources/app.asar"
)


class ReviewedClientTests(unittest.TestCase):
    @unittest.skipUnless(INSTALLED_ASAR.is_file(), "Reviewed installed ASAR is unavailable")
    def test_reviewed_build_changes_only_korean_ui_modules(self):
        original = INSTALLED_ASAR.read_bytes()
        if patch.digest(original) != patch.REVIEWED_ORIGINALS["2.37.0"]:
            self.skipTest("Installed app.asar is not the reviewed 2.37.0 original")
        prepared, details = patch.build_patch(original)
        _, original_files = patch.read_archive(original)
        _, prepared_files = patch.read_archive(prepared)
        expected = {"dist/menu.js", "dist/preload.js", "dist/updater.js"}
        self.assertEqual(set(details["changedFiles"]), expected)
        self.assertNotIn(b"__antigravityClientGuardrailsRemoved237", prepared)
        protected_prefixes = (
            "dist/guest", "dist/webview", "dist/browserStream/", "dist/wcvZOrderController.js"
        )
        for name, before in original_files.items():
            if name.startswith(protected_prefixes):
                self.assertEqual(prepared_files[name], before, name)


if __name__ == "__main__":
    unittest.main()
