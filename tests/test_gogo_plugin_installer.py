import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SOURCE_PLUGIN = ROOT / "plugins" / "wow-gogo"


FAKE_AGY = '''#!/usr/bin/env python3
import os
from pathlib import Path
import shutil
import sys

target = Path(os.environ["FAKE_PLUGIN_TARGET"])
args = sys.argv[1:]
if args[:2] == ["plugin", "validate"]:
    raise SystemExit(0)
if args[:2] == ["plugin", "install"]:
    source = Path(args[2])
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    raise SystemExit(0)
if args == ["plugin", "uninstall", "wow-gogo"]:
    if target.exists():
        shutil.rmtree(target)
    raise SystemExit(0)
raise SystemExit(2)
'''


class GogoPluginInstallerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.source = self.root / "source"
        shutil.copytree(SOURCE_PLUGIN, self.source)
        self.target = self.root / "installed" / "wow-gogo"
        self.state = self.root / "state" / "manifest.json"
        self.agy = self.root / "agy.py"
        self.agy.write_text(FAKE_AGY, encoding="utf-8")
        self.environment = dict(os.environ, FAKE_PLUGIN_TARGET=str(self.target))

    def tearDown(self):
        self.temporary.cleanup()

    def run_installer(self, action, check=True):
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "gogo_plugin.py"),
                action,
                "--agy",
                str(self.agy),
                "--source",
                str(self.source),
                "--target",
                str(self.target),
                "--state",
                str(self.state),
            ],
            env=self.environment,
            check=False,
            text=True,
            capture_output=True,
        )
        if check and result.returncode:
            self.fail(result.stdout + result.stderr)
        return result

    def test_install_upgrade_status_and_restore(self):
        self.run_installer("install")
        status = json.loads(self.run_installer("status").stdout)
        self.assertTrue(status["installed"])
        self.assertTrue(status["managed"])

        skill = self.source / "skills" / "gogo" / "SKILL.md"
        skill.write_text(skill.read_text(encoding="utf-8") + "\nUpgrade fixture.\n", encoding="utf-8")
        self.run_installer("install")
        self.assertIn("Upgrade fixture", (self.target / "skills/gogo/SKILL.md").read_text())

        self.run_installer("restore")
        self.assertFalse(self.target.exists())

    def test_user_modified_plugin_is_not_overwritten_or_removed(self):
        self.run_installer("install")
        hook = self.target / "scripts" / "gogo_hook.py"
        hook.write_text(hook.read_text(encoding="utf-8") + "\n# user edit\n", encoding="utf-8")

        install = self.run_installer("install", check=False)
        self.assertNotEqual(install.returncode, 0)
        self.assertIn("refusing to overwrite", install.stdout)

        restore = self.run_installer("restore", check=False)
        self.assertNotEqual(restore.returncode, 0)
        self.assertIn("refusing to remove", restore.stdout)
        self.assertTrue(self.target.exists())


if __name__ == "__main__":
    unittest.main()
