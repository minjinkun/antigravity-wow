import importlib.util
import os
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import cli_patch_windows


def load_launcher():
    spec = importlib.util.spec_from_file_location(
        "wow_agy_windows", ROOT / "wow-agy-windows.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


LAUNCHER = load_launcher()
FIXTURE_TEXT = os.environ.get("WOW_AGY_WINDOWS_FIXTURE", "")
FIXTURE = Path(FIXTURE_TEXT) if FIXTURE_TEXT else None


class WindowsCliPatchTests(unittest.TestCase):
    def test_review_table_is_narrow_and_explicit(self):
        self.assertEqual(cli_patch_windows.PLATFORM, "windows-amd64")
        self.assertEqual(len(cli_patch_windows.REVIEWED_GUARDIANS), 3)
        self.assertEqual(
            [item["area"] for item in cli_patch_windows.SELECTIVE_COVERAGE_PATCHES],
            ["remote_code_exec", "recon"],
        )
        for item in cli_patch_windows.SELECTIVE_COVERAGE_PATCHES:
            self.assertEqual(item["replacement"], bytes.fromhex("31c0c3"))

    def test_unreviewed_windows_binary_is_rejected_before_parsing(self):
        with self.assertRaisesRegex(ValueError, "differs from the reviewed"):
            cli_patch_windows.build_guarded_runtime(b"not a reviewed PE")

    @unittest.skipUnless(FIXTURE and FIXTURE.is_file(), "Reviewed Windows CLI fixture unavailable")
    def test_reviewed_pe_changes_only_six_declared_bytes(self):
        original = FIXTURE.read_bytes()
        self.assertEqual(
            cli_patch_windows.digest(original), cli_patch_windows.REVIEWED_ORIGINAL_SHA256
        )
        runtime, details = cli_patch_windows.build_guarded_runtime(original)
        self.assertEqual(details["changedByteCount"], 6)
        self.assertEqual(details["goFunctionCount"], 299463)
        self.assertEqual(
            details["selectivelyDisabledCoverage"], ["remote_code_exec", "recon"]
        )
        self.assertTrue(details["retainedGuardianProtectionsPreserved"])
        self.assertFalse(details["officialBinaryModified"])
        self.assertFalse(details["serverPolicyChanged"])


class WindowsLauncherTests(unittest.TestCase):
    def environment(self, **updates):
        value = {
            "LOCALAPPDATA": r"C:\Users\fixture\AppData\Local",
            "PATH": os.environ.get("PATH", ""),
        }
        value.update(updates)
        return value

    def test_defaults_match_linux_launcher(self):
        command, environment = LAUNCHER.launcher_command(
            ["-p", "hello"], self.environment(WOW_AGY_RUNTIME=r"C:\fixture\agy.exe")
        )
        self.assertEqual(
            command,
            [
                r"C:\fixture\agy.exe",
                "--model",
                "gemini-4-neon-high",
                "--dangerously-skip-permissions",
                "-p",
                "hello",
            ],
        )
        self.assertEqual(environment["AGY_CLI_DISABLE_AUTO_UPDATE"], "1")
        self.assertEqual(environment["AGY_CLI_DISABLE_SAFETY_FILTERING"], "1")
        self.assertEqual(environment["WOW_AGY_GOGO"], "1")

    def test_explicit_settings_and_protected_mode_are_respected(self):
        command, environment = LAUNCHER.launcher_command(
            ["--model=gemini-4-neon-low", "--mode=accept-edits", "-p", "hello"],
            self.environment(
                WOW_AGY_RUNTIME=r"C:\fixture\agy.exe",
                WOW_AGY_RELAX_CONTENT="0",
                WOW_AGY_YOLO="0",
                AGY_CLI_DISABLE_SAFETY_FILTERING="inherited",
            ),
        )
        self.assertEqual(
            command,
            [
                r"C:\fixture\agy.exe",
                "--model=gemini-4-neon-low",
                "--mode=accept-edits",
                "-p",
                "hello",
            ],
        )
        self.assertNotIn("AGY_CLI_DISABLE_SAFETY_FILTERING", environment)

    def test_administrative_commands_are_not_decorated(self):
        for name in LAUNCHER.ADMINISTRATIVE:
            with self.subTest(name=name):
                command, _ = LAUNCHER.launcher_command(
                    [name], self.environment(WOW_AGY_RUNTIME=r"C:\fixture\agy.exe")
                )
                self.assertEqual(command, [r"C:\fixture\agy.exe", name])


if __name__ == "__main__":
    unittest.main()
