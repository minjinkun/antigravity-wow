from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import binary_patch


INSTALLED_BINARY = Path(
    "/mnt/c/Users/user/AppData/Local/Programs/antigravity/resources/bin/language_server.exe"
)


class BinaryPatchTests(unittest.TestCase):
    def test_patch_table_is_explicit_and_unique(self):
        symbols = [item["symbol"] for item in binary_patch.PATCH_SPECS]
        self.assertEqual(len(symbols), 3)
        self.assertEqual(len(symbols), len(set(symbols)))
        for item in binary_patch.PATCH_SPECS:
            self.assertGreaterEqual(len(item["expected"]), len(item["replacement"]))
            self.assertIn(item["category"], {"agent_monitoring", "policy_guardian"})
        joined = "\n".join(symbols)
        for excluded in ("/permissions/", "/browser/", "/computer/", "RunCommandHandler"):
            self.assertNotIn(excluded, joined)

    def test_unreviewed_input_is_rejected_before_parsing(self):
        with self.assertRaisesRegex(ValueError, "differs from the reviewed"):
            binary_patch.apply_patch_specs(b"not the reviewed executable")

    @unittest.skipUnless(INSTALLED_BINARY.is_file(), "Reviewed installed binary is unavailable")
    def test_reviewed_binary_resolves_and_changes_only_declared_prefixes(self):
        original = INSTALLED_BINARY.read_bytes()
        if binary_patch.digest(original) != binary_patch.REVIEWED_ORIGINAL_SHA256:
            self.skipTest("Installed language_server.exe is not the reviewed original")
        patched, details = binary_patch.apply_patch_specs(original)
        self.assertEqual(details["functionCount"], 3)
        self.assertEqual(details["changedByteCount"], 11)
        self.assertEqual(details["originalSHA256"], binary_patch.REVIEWED_ORIGINAL_SHA256)
        self.assertNotEqual(details["patchedSHA256"], details["originalSHA256"])
        self.assertEqual(details["serverPolicyChanged"], False)
        symbols, _ = binary_patch.resolve_go_symbols(
            patched, (item["symbol"] for item in binary_patch.PATCH_SPECS)
        )
        for item in binary_patch.PATCH_SPECS:
            offset = symbols[item["symbol"]]["fileOffset"]
            self.assertEqual(
                patched[offset:offset + len(item["replacement"])], item["replacement"]
            )


if __name__ == "__main__":
    unittest.main()
