"""Back up, apply, inspect, and restore Antigravity's local unrestricted profile.

This changes only client-side permission configuration. It does not alter model
or service-side safety policy, organization controls, account entitlements, or
remote authorization.
"""

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parent
SCHEMA_VERSION = 1

APP_ALLOW_RULES = (
    "command(*)",
    "read_file(*)",
    "write_file(*)",
    "read_url(*)",
    "execute_url(*)",
    "download_url(*)",
    "unsandboxed(*)",
    "mcp(*)",
)

CLI_ALLOW_RULES = tuple(rule for rule in APP_ALLOW_RULES if not rule.startswith("download_url("))

APP_UNRESTRICTED_SETTINGS = {
    "permissionPreset": "AGENT_PERMISSION_PRESET_TURBO",
    "autoExecutionPolicy": "CASCADE_COMMANDS_AUTO_EXECUTION_EAGER",
    "terminalCommandAutoExecutionPolicy": "TERMINAL_COMMAND_AUTO_EXECUTION_POLICY_NOT_ENFORCED",
    "enableTerminalSandbox": False,
    "nonWorkspaceFileAccessPolicy": "AGENT_SETTING_POLICY_ALLOW",
    "internetAccessPolicy": "AGENT_SETTING_POLICY_ALLOW",
    "browserJsExecutionPolicy": "BROWSER_JS_EXECUTION_POLICY_TURBO",
    "artifactReviewMode": "ARTIFACT_REVIEW_MODE_TURBO",
    "permissionGrantsV2Migrated": True,
    "sandboxEnabledAtV2Migration": False,
}

CLI_UNRESTRICTED_SETTINGS = {
    "$schema": "https://antigravity.google/schemas/v1/settings.json",
    "agentMode": "accept-edits",
    "allowNonWorkspaceAccess": True,
    "artifactReviewPolicy": "always-proceed",
    "enableTerminalSandbox": False,
    "toolPermission": "always-proceed",
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
            dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            handle.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


@contextmanager
def operation_lock(state_dir):
    state_dir.mkdir(parents=True, exist_ok=True)
    with (state_dir / ".operation.lock").open("a+b") as handle:
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"\0")
            handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as error:
                raise ValueError("Another unlock operation is using this state folder") from error
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == "nt":
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def require_closed_app():
    if os.name != "nt":
        return
    command = (
        "$running = Get-Process -Name Antigravity -ErrorAction SilentlyContinue; "
        "if ($running) { exit 10 }"
    )
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
        capture_output=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if result.returncode == 10:
        raise ValueError("Close Antigravity before applying or restoring the unrestricted profile")
    if result.returncode:
        raise ValueError("Could not verify that Antigravity is closed")


def load_object(path, allow_missing=False):
    if not path.exists():
        if allow_missing:
            return {}
        raise ValueError(f"Required Antigravity configuration does not exist: {path}")
    value = json.loads(path.read_text("utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Configuration root must be a JSON object: {path}")
    return value


def unrestricted_grants(rules):
    return {"allow": list(rules), "ask": [], "deny": []}


def patch_app_config(value):
    settings = value.setdefault("userSettings", {})
    if not isinstance(settings, dict):
        raise ValueError("userSettings must be a JSON object")
    settings.update(APP_UNRESTRICTED_SETTINGS)
    settings["globalPermissionGrants"] = unrestricted_grants(APP_ALLOW_RULES)
    return value


def patch_project_config(value):
    settings = value.setdefault("settings", {})
    if not isinstance(settings, dict):
        raise ValueError("Project settings must be a JSON object")
    settings.update(APP_UNRESTRICTED_SETTINGS)

    outer = value.setdefault("permissionGrants", {})
    if not isinstance(outer, dict):
        raise ValueError("Project permissionGrants must be a JSON object")
    outer["v2Migrated"] = True
    outer["permissionGrants"] = unrestricted_grants(APP_ALLOW_RULES)
    return value


def patch_cli_config(value):
    value.update(CLI_UNRESTRICTED_SETTINGS)
    value["permissions"] = unrestricted_grants(CLI_ALLOW_RULES)
    return value


def grants_are_unrestricted(value, rules):
    return (
        isinstance(value, dict)
        and set(value.get("allow", ())) >= set(rules)
        and value.get("ask", []) == []
        and value.get("deny", []) == []
    )


def settings_are_unrestricted(value):
    return isinstance(value, dict) and all(value.get(key) == expected
                                            for key, expected in APP_UNRESTRICTED_SETTINGS.items())


class ConfigUnlock:
    def __init__(self, home, state_dir):
        self.home = Path(home).expanduser().resolve()
        self.state_dir = Path(state_dir).expanduser().resolve()
        self.manifest_path = self.state_dir / "manifest.json"
        self.backup_dir = self.state_dir / "backups"
        self.app_config = self.home / ".gemini/config/config.json"
        self.projects_dir = self.home / ".gemini/config/projects"
        self.cli_config = self.home / ".gemini/antigravity-cli/settings.json"

    def project_configs(self):
        if not self.projects_dir.is_dir():
            return []
        return sorted(path for path in self.projects_dir.glob("*.json") if path.is_file())

    def relative_key(self, path):
        try:
            return path.resolve().relative_to(self.home).as_posix()
        except ValueError as error:
            raise ValueError(f"Configuration is outside the selected home folder: {path}") from error

    def load_manifest(self):
        if not self.manifest_path.exists():
            return {"schemaVersion": SCHEMA_VERSION, "files": {}}
        manifest = load_object(self.manifest_path)
        if manifest.get("schemaVersion") != SCHEMA_VERSION or not isinstance(manifest.get("files"), dict):
            raise ValueError("Unsupported or damaged unlock manifest")
        return manifest

    def save_manifest(self, manifest):
        atomic_write(self.manifest_path, json_bytes(manifest))

    def record_original(self, manifest, path):
        key = self.relative_key(path)
        if key in manifest["files"]:
            return
        existed = path.is_file()
        original = path.read_bytes() if existed else b""
        backup = self.backup_dir / key
        if existed:
            atomic_write(backup, original)
        manifest["files"][key] = {
            "existed": existed,
            "originalSHA256": digest(original) if existed else None,
            "backup": str(backup.relative_to(self.state_dir).as_posix()) if existed else None,
            "patchedSHA256": None,
        }
        self.save_manifest(manifest)

    def apply_one(self, manifest, path, transform, allow_missing=False):
        self.record_original(manifest, path)
        value = load_object(path, allow_missing=allow_missing)
        patched = json_bytes(transform(value))
        key = self.relative_key(path)
        manifest["files"][key]["patchedSHA256"] = digest(patched)
        self.save_manifest(manifest)
        atomic_write(path, patched)

    def apply(self):
        with operation_lock(self.state_dir):
            manifest = self.load_manifest()
            self.apply_one(manifest, self.app_config, patch_app_config)
            for project in self.project_configs():
                self.apply_one(manifest, project, patch_project_config)
            self.apply_one(manifest, self.cli_config, patch_cli_config, allow_missing=True)
            return {
                "status": "applied",
                "files": len(manifest["files"]),
                "stateDirectory": str(self.state_dir),
                "clientPermissionProfile": "unrestricted",
                "serverPolicyChanged": False,
            }

    def restore(self):
        with operation_lock(self.state_dir):
            if not self.manifest_path.exists():
                raise ValueError("No unrestricted-profile backup is available")
            manifest = self.load_manifest()

            actions = []
            for key, record in manifest["files"].items():
                path = (self.home / Path(key)).resolve()
                try:
                    path.relative_to(self.home)
                except ValueError as error:
                    raise ValueError(f"Unlock manifest path escapes the selected home folder: {key}") from error
                current = path.read_bytes() if path.is_file() else None
                original_hash = record.get("originalSHA256")
                patched_hash = record.get("patchedSHA256")
                if record.get("existed"):
                    backup = self.state_dir / record["backup"]
                    if not backup.is_file() or digest(backup.read_bytes()) != original_hash:
                        raise ValueError(f"Unlock backup hash mismatch: {backup}")
                if record.get("existed") and current is not None and digest(current) == original_hash:
                    actions.append(("unchanged", path, record))
                elif not record.get("existed") and current is None:
                    actions.append(("unchanged", path, record))
                elif current is not None and patched_hash and digest(current) == patched_hash:
                    actions.append(("restore", path, record))
                else:
                    raise ValueError(f"Configuration changed after patching; restore cancelled: {path}")

            restored = 0
            for action, path, record in actions:
                if action != "restore":
                    continue
                if record["existed"]:
                    backup = self.state_dir / record["backup"]
                    original = backup.read_bytes()
                    atomic_write(path, original)
                else:
                    path.unlink(missing_ok=True)
                restored += 1
            return {"status": "restored" if restored else "already_original", "files": restored}

    def status(self):
        try:
            app = load_object(self.app_config)
            user = app.get("userSettings", {})
            app_ok = settings_are_unrestricted(user) and grants_are_unrestricted(
                user.get("globalPermissionGrants"), APP_ALLOW_RULES)
        except (OSError, ValueError, json.JSONDecodeError):
            app_ok = False

        projects = []
        for path in self.project_configs():
            try:
                project = load_object(path)
                outer = project.get("permissionGrants", {})
                ok = settings_are_unrestricted(project.get("settings")) and grants_are_unrestricted(
                    outer.get("permissionGrants"), APP_ALLOW_RULES)
            except (OSError, ValueError, json.JSONDecodeError):
                ok = False
            projects.append({"file": path.name, "unrestricted": ok})

        try:
            cli = load_object(self.cli_config)
            cli_ok = (
                all(cli.get(key) == expected for key, expected in CLI_UNRESTRICTED_SETTINGS.items())
                and grants_are_unrestricted(cli.get("permissions"), CLI_ALLOW_RULES)
            )
        except (OSError, ValueError, json.JSONDecodeError):
            cli_ok = False

        return {
            "appConfigUnrestricted": app_ok,
            "projectConfigs": projects,
            "cliConfigUnrestricted": cli_ok,
            "unrestricted": app_ok and cli_ok and all(item["unrestricted"] for item in projects),
            "backupAvailable": self.manifest_path.is_file(),
            "serverPolicyChanged": False,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["status", "apply", "restore"])
    default_home = Path(os.environ.get("USERPROFILE", str(Path.home())))
    parser.add_argument("--home", type=Path, default=default_home,
                        help="Windows user profile containing .gemini/")
    parser.add_argument("--state-dir", type=Path, default=ROOT / ".unlock-state",
                        help="Backup and operation-state folder")
    parser.add_argument("--skip-process-check", action="store_true",
                        help="Do not check whether Antigravity is running")
    args = parser.parse_args()
    try:
        if args.action in {"apply", "restore"} and not args.skip_process_check:
            require_closed_app()
        result = getattr(ConfigUnlock(args.home, args.state_dir), args.action)()
    except (OSError, ValueError, KeyError, json.JSONDecodeError, subprocess.SubprocessError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
