import json
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from windows_install import LauncherFiles, stage_windows_plugin


class WindowsInstallHelpersTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def test_staged_plugin_uses_an_absolute_windows_python_command(self):
        source = stage_windows_plugin(self.root / "state", Path(sys.executable))
        hooks = json.loads((source / "hooks.json").read_text(encoding="utf-8"))
        group = hooks["wow-gogo-persistent-goal"]
        for event in ("PreInvocation", "Stop"):
            command = group[event][0]["command"]
            self.assertIn(str(Path(sys.executable).resolve()), command)
            self.assertIn("./scripts/gogo_hook.py", command)
            self.assertNotIn("python3 ./scripts", command)

    def test_launcher_install_status_restore_and_user_edit_protection(self):
        launcher = LauncherFiles(
            self.root / "local", self.root / "state", Path(sys.executable)
        )
        installed = launcher.install()
        self.assertTrue(installed["installed"])
        self.assertTrue(installed["managed"])
        command = launcher.command.read_text(encoding="utf-8")
        self.assertIn(str(Path(sys.executable).resolve()), command)
        self.assertIn("wow-agy-windows.py", command)

        launcher.command.write_text(command + "REM user edit\r\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "refusing to overwrite"):
            launcher.install()
        with self.assertRaisesRegex(ValueError, "changed after installation"):
            launcher.restore()

    def test_unmodified_launcher_restores_cleanly(self):
        launcher = LauncherFiles(
            self.root / "local", self.root / "state", Path(sys.executable)
        )
        launcher.install()
        result = launcher.restore()
        self.assertEqual(result["status"], "restored")
        self.assertFalse(launcher.command.exists())
        self.assertFalse(launcher.launcher.exists())


if __name__ == "__main__":
    unittest.main()
