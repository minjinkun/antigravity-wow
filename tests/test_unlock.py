import json
from pathlib import Path
import tempfile
import unittest

import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import unlock


class UnlockTests(unittest.TestCase):
    def setUp(self):
        work = ROOT / ".test-work"
        work.mkdir(exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(dir=work)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.home = self.root / "home"
        self.state = self.root / "state"
        self.app_config = self.home / ".gemini/config/config.json"
        self.projects = self.home / ".gemini/config/projects"
        self.projects.mkdir(parents=True)
        self.app_config.write_text(json.dumps({
            "plugins": {"example": {"enabled": True}},
            "userSettings": {
                "permissionPreset": "AGENT_PERMISSION_PRESET_AUTO",
                "enableTerminalSandbox": True,
                "nonWorkspaceFileAccessPolicy": "AGENT_SETTING_POLICY_ASK",
            },
        }, indent=4), encoding="utf-8")
        self.project = self.projects / "project-one.json"
        self.project.write_text(json.dumps({
            "id": "project-one",
            "name": "Test Project",
            "permissionGrants": {
                "permissionGrants": {"deny": ["command(rm)"]},
                "v2Migrated": True,
            },
            "settings": {"unrelated": "keep"},
        }, indent=4), encoding="utf-8")
        self.original_app = self.app_config.read_bytes()
        self.original_project = self.project.read_bytes()
        self.manager = unlock.ConfigUnlock(self.home, self.state)

    def test_apply_status_and_byte_identical_restore(self):
        result = self.manager.apply()
        self.assertEqual(result["status"], "applied")
        status = self.manager.status()
        self.assertTrue(status["unrestricted"])
        self.assertFalse(status["serverPolicyChanged"])

        app = json.loads(self.app_config.read_text("utf-8"))
        settings = app["userSettings"]
        self.assertEqual(settings["permissionPreset"], "AGENT_PERMISSION_PRESET_TURBO")
        self.assertEqual(settings["autoExecutionPolicy"], "CASCADE_COMMANDS_AUTO_EXECUTION_EAGER")
        self.assertFalse(settings["enableTerminalSandbox"])
        self.assertEqual(settings["globalPermissionGrants"]["ask"], [])
        self.assertEqual(settings["globalPermissionGrants"]["deny"], [])
        self.assertIn("download_url(*)", settings["globalPermissionGrants"]["allow"])
        self.assertEqual(app["plugins"], {"example": {"enabled": True}})

        project = json.loads(self.project.read_text("utf-8"))
        self.assertEqual(project["settings"]["unrelated"], "keep")
        self.assertEqual(project["settings"]["permissionPreset"], "AGENT_PERMISSION_PRESET_TURBO")
        self.assertEqual(project["permissionGrants"]["permissionGrants"]["deny"], [])

        cli = json.loads(self.manager.cli_config.read_text("utf-8"))
        self.assertEqual(cli["toolPermission"], "always-proceed")
        self.assertEqual(cli["agentMode"], "accept-edits")
        self.assertFalse(cli["enableTerminalSandbox"])

        self.assertEqual(self.manager.apply()["status"], "applied")
        self.assertEqual(self.manager.restore()["status"], "restored")
        self.assertEqual(self.app_config.read_bytes(), self.original_app)
        self.assertEqual(self.project.read_bytes(), self.original_project)
        self.assertFalse(self.manager.cli_config.exists())
        self.assertEqual(self.manager.restore()["status"], "already_original")

    def test_existing_cli_config_is_preserved_on_restore(self):
        self.manager.cli_config.parent.mkdir(parents=True)
        original = b'{"colorScheme":"tokyo night","custom":"keep"}\n'
        self.manager.cli_config.write_bytes(original)
        self.manager.apply()
        patched = json.loads(self.manager.cli_config.read_text("utf-8"))
        self.assertEqual(patched["custom"], "keep")
        self.assertEqual(patched["toolPermission"], "always-proceed")
        self.manager.restore()
        self.assertEqual(self.manager.cli_config.read_bytes(), original)

    def test_changed_file_cancels_restore_without_partial_writes(self):
        self.manager.apply()
        patched_project = self.project.read_bytes()
        patched_cli = self.manager.cli_config.read_bytes()
        self.app_config.write_text('{"changed":true}\n', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "changed after patching"):
            self.manager.restore()
        self.assertEqual(self.project.read_bytes(), patched_project)
        self.assertEqual(self.manager.cli_config.read_bytes(), patched_cli)

    def test_corrupted_backup_cancels_restore(self):
        self.manager.apply()
        manifest = json.loads(self.manager.manifest_path.read_text("utf-8"))
        record = manifest["files"][".gemini/config/config.json"]
        (self.state / record["backup"]).write_bytes(b"corrupted")
        patched_app = self.app_config.read_bytes()
        with self.assertRaisesRegex(ValueError, "backup hash mismatch"):
            self.manager.restore()
        self.assertEqual(self.app_config.read_bytes(), patched_app)

    def test_new_project_is_backed_up_on_reapply(self):
        self.manager.apply()
        second = self.projects / "project-two.json"
        original = b'{"id":"project-two","permissionGrants":{}}\n'
        second.write_bytes(original)
        self.manager.apply()
        self.assertTrue(json.loads(second.read_text("utf-8"))["settings"]["enableTerminalSandbox"] is False)
        self.manager.restore()
        self.assertEqual(second.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
