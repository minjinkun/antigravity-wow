import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import cli_patch


INSTALLED_AGY = Path.home() / ".local/bin/agy"


class CliPatchTests(unittest.TestCase):
    def test_guardian_table_is_explicit_and_unique(self):
        symbols = [item["symbol"] for item in cli_patch.REVIEWED_GUARDIANS]
        self.assertEqual(len(symbols), 3)
        self.assertEqual(len(symbols), len(set(symbols)))
        for item in cli_patch.REVIEWED_GUARDIANS:
            self.assertGreater(len(item["expected"]), 0)
            self.assertIn(item["category"], {"agent_monitoring", "policy_guardian"})

    def test_selective_coverage_patch_is_narrow_and_explicit(self):
        self.assertEqual(
            [item["area"] for item in cli_patch.SELECTIVE_COVERAGE_PATCHES],
            ["remote_code_exec", "recon"],
        )
        for item in cli_patch.SELECTIVE_COVERAGE_PATCHES:
            self.assertEqual(item["replacement"], bytes.fromhex("31c0c3"))
            self.assertEqual(item["unsetDefault"], "disabled")
        self.assertIn("secret_egress", cli_patch.PRESERVED_COVERAGE)
        self.assertIn("destructive_action", cli_patch.PRESERVED_COVERAGE)
        self.assertIn("post_exec_tampering", cli_patch.PRESERVED_COVERAGE)

    def test_unreviewed_input_is_rejected_before_parsing(self):
        with self.assertRaisesRegex(ValueError, "differs from the reviewed"):
            cli_patch.build_guarded_runtime(b"not the reviewed executable")

    @unittest.skipUnless(INSTALLED_AGY.is_file(), "Reviewed Antigravity CLI is unavailable")
    def test_reviewed_binary_changes_only_selected_coverage_getters(self):
        original = INSTALLED_AGY.read_bytes()
        if cli_patch.digest(original) != cli_patch.REVIEWED_ORIGINAL_SHA256:
            self.skipTest("Installed agy is not the reviewed release")
        runtime, details = cli_patch.build_guarded_runtime(original)
        self.assertNotEqual(runtime, original)
        self.assertEqual(details["changedByteCount"], 6)
        self.assertEqual(details["functionCount"], 2)
        self.assertEqual(details["reviewedGuardianFunctionCount"], 3)
        self.assertTrue(details["guardianRuntimePreserved"])
        self.assertTrue(details["retainedGuardianProtectionsPreserved"])
        self.assertEqual(
            details["selectivelyDisabledCoverage"], ["remote_code_exec", "recon"]
        )
        self.assertTrue(details["safetyFilteringOverrideAvailable"])
        self.assertFalse(details["officialBinaryModified"])
        self.assertFalse(details["serverPolicyChanged"])
        symbols, _ = cli_patch.resolve_go_symbols(
            runtime, (item["symbol"] for item in cli_patch.REVIEWED_GUARDIANS)
        )
        for item in cli_patch.REVIEWED_GUARDIANS:
            offset = symbols[item["symbol"]]["fileOffset"]
            self.assertEqual(
                runtime[offset:offset + len(item["expected"])], item["expected"]
            )
        symbols, _ = cli_patch.resolve_go_symbols(
            runtime, (item["symbol"] for item in cli_patch.SELECTIVE_COVERAGE_PATCHES)
        )
        for item in cli_patch.SELECTIVE_COVERAGE_PATCHES:
            offset = symbols[item["symbol"]]["fileOffset"]
            self.assertEqual(
                runtime[offset:offset + len(item["replacement"])], item["replacement"]
            )


@unittest.skipIf(os.name == "nt", "wow-agy is a Linux launcher")
class WowAgyLauncherTests(unittest.TestCase):
    def run_launcher(self, arguments, **updates):
        with tempfile.TemporaryDirectory() as folder:
            fake = Path(folder) / "fake-agy"
            fake.write_text(
                "#!/usr/bin/env python3\n"
                "import json, os, sys\n"
                "print(json.dumps({'args': sys.argv[1:], "
                "'autoUpdate': os.environ.get('AGY_CLI_DISABLE_AUTO_UPDATE'), "
                "'relaxed': os.environ.get('AGY_CLI_DISABLE_SAFETY_FILTERING'), "
                "'gogo': os.environ.get('WOW_AGY_GOGO')}))\n",
                encoding="utf-8",
            )
            fake.chmod(0o755)
            environment = dict(os.environ, WOW_AGY_RUNTIME=str(fake), **updates)
            result = subprocess.run(
                [str(ROOT / "wow-agy"), *arguments],
                check=True,
                capture_output=True,
                text=True,
                env=environment,
            )
            return json.loads(result.stdout)

    def test_defaults_to_neon_relaxed_content_and_yolo(self):
        result = self.run_launcher(["-p", "hello"])
        self.assertEqual(result["autoUpdate"], "1")
        self.assertEqual(result["relaxed"], "1")
        self.assertEqual(result["gogo"], "1")
        self.assertEqual(
            result["args"],
            [
                "--model", "gemini-4-neon-high",
                "--dangerously-skip-permissions",
                "-p", "hello",
            ],
        )

    def test_explicit_model_and_mode_are_respected(self):
        result = self.run_launcher(
            ["--model=gemini-4-neon-low", "--mode=accept-edits", "-p", "hello"]
        )
        self.assertEqual(
            result["args"],
            [
                "--model=gemini-4-neon-low", "--mode=accept-edits", "-p", "hello",
            ],
        )

    def test_explicit_agent_is_respected(self):
        result = self.run_launcher(["--agent=other", "-p", "hello"])
        self.assertNotIn("wow-security", result["args"])
        self.assertEqual(result["args"].count("--agent=other"), 1)

    def test_normal_agent_is_default_and_custom_agent_is_opt_in(self):
        normal = self.run_launcher(["-p", "hello"])
        self.assertNotIn("--agent", normal["args"])
        custom = self.run_launcher(["-p", "hello"], WOW_AGY_AGENT="other")
        self.assertEqual(custom["args"][:2], ["--model", "gemini-4-neon-high"])
        self.assertIn("--agent", custom["args"])
        self.assertIn("other", custom["args"])

    def test_relaxed_content_and_yolo_can_be_disabled_together(self):
        result = self.run_launcher(
            ["-p", "hello"],
            WOW_AGY_RELAX_CONTENT="0",
            WOW_AGY_YOLO="0",
            AGY_CLI_DISABLE_SAFETY_FILTERING="inherited",
        )
        self.assertIsNone(result["relaxed"])
        self.assertIn("auto", result["args"])
        self.assertNotIn("--dangerously-skip-permissions", result["args"])

    def test_yolo_can_be_disabled_without_disabling_relaxed_content(self):
        result = self.run_launcher(["-p", "hello"], WOW_AGY_YOLO="0")
        self.assertEqual(result["relaxed"], "1")
        self.assertIn("--mode", result["args"])
        self.assertNotIn("--dangerously-skip-permissions", result["args"])

    def test_login_is_not_decorated_with_agent_flags(self):
        result = self.run_launcher(["login"])
        self.assertEqual(result["args"], ["login"])

    def test_all_official_subcommands_are_not_decorated(self):
        for command in (
            "acp", "agent", "agents", "agentview", "changelog", "conversations", "help", "install",
            "login", "logout", "mcp", "mic-serve", "models", "plugin", "plugins",
            "remote-control", "server", "update", "usage",
        ):
            with self.subTest(command=command):
                result = self.run_launcher([command])
                self.assertEqual(result["args"], [command])

    def test_goal_is_dispatched_to_the_persistent_goal_manager(self):
        with tempfile.TemporaryDirectory() as folder:
            fake_runtime = Path(folder) / "fake-agy"
            fake_runtime.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            fake_runtime.chmod(0o755)
            fake_manager = Path(folder) / "goal-manager.py"
            fake_manager.write_text(
                "import json, os, sys\n"
                "print(json.dumps({'args': sys.argv[1:], "
                "'runtime': os.environ.get('WOW_AGY_RUNTIME'), "
                "'relaxed': os.environ.get('AGY_CLI_DISABLE_SAFETY_FILTERING')}))\n",
                encoding="utf-8",
            )
            environment = dict(
                os.environ,
                WOW_AGY_RUNTIME=str(fake_runtime),
                WOW_AGY_GOAL_MANAGER=str(fake_manager),
            )
            result = subprocess.run(
                [str(ROOT / "wow-agy"), "goal", "status", "--json"],
                check=True,
                capture_output=True,
                text=True,
                env=environment,
            )
            payload = json.loads(result.stdout)
            self.assertEqual(payload["args"], ["status", "--json"])
            self.assertEqual(payload["runtime"], str(fake_runtime))
            self.assertEqual(payload["relaxed"], "1")


if __name__ == "__main__":
    unittest.main()
