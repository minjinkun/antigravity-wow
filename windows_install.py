#!/usr/bin/env python3
"""Install, inspect, or restore wow-agy on Windows x64."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

from cli_patch_windows import REVIEWED_ORIGINAL_SHA256, VERSION, WindowsCliPatch
import gogo_plugin
from memory_overlay import MemoryOverlay
from prompt_overlay import PromptOverlay, atomic_write, digest


ROOT = Path(__file__).resolve().parent
PLUGIN_FILES = (
    "plugin.json",
    "hooks.json",
    "scripts/gogo_hook.py",
    "skills/gogo/SKILL.md",
)


def json_bytes(value: dict) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def file_hash(path: Path) -> str | None:
    return digest(path.read_bytes()) if path.is_file() else None


def runtime_path(local_app_data: Path) -> Path:
    name = f"wow-agy-{VERSION}-{REVIEWED_ORIGINAL_SHA256[:12]}"
    return local_app_data / "agy" / "wow" / name / "agy.exe"


def stage_windows_plugin(state_root: Path, python: Path) -> Path:
    source = ROOT / "plugins" / "wow-gogo"
    source_hash = gogo_plugin.digest(source)
    key = hashlib.sha256(
        (source_hash + "\0" + str(python.resolve())).encode("utf-8")
    ).hexdigest()[:16]
    target = state_root / "plugin-sources" / key / "wow-gogo"
    if target.exists():
        gogo_plugin.digest(target)
        return target

    for relative in PLUGIN_FILES:
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        if relative == "hooks.json":
            hooks = json.loads((source / relative).read_text(encoding="utf-8"))
            command = subprocess.list2cmdline([str(python.resolve()), "./scripts/gogo_hook.py"])
            for group in hooks.values():
                for event in ("PreInvocation", "Stop"):
                    for handler in group.get(event, []):
                        handler["command"] = command
            atomic_write(destination, json_bytes(hooks))
        else:
            atomic_write(destination, (source / relative).read_bytes())
    gogo_plugin.digest(target)
    return target


class LauncherFiles:
    def __init__(self, local_app_data: Path, state_root: Path, python: Path):
        self.bin_dir = local_app_data / "agy" / "bin"
        self.support_dir = local_app_data / "agy" / "wow" / "launcher"
        self.command = self.bin_dir / "wow-agy.cmd"
        self.launcher = self.support_dir / "wow-agy-windows.py"
        self.manifest = state_root / "launcher" / "manifest.json"
        self.python = python.resolve()

    def desired(self) -> dict[Path, bytes]:
        python = str(self.python).replace("%", "%%")
        launcher = str(self.launcher).replace("%", "%%")
        command = (
            "@echo off\r\n"
            f'"{python}" "{launcher}" %*\r\n'
            "exit /b %errorlevel%\r\n"
        ).encode("utf-8")
        return {
            self.command: command,
            self.launcher: (ROOT / "wow-agy-windows.py").read_bytes(),
        }

    def _load(self) -> dict | None:
        if not self.manifest.is_file():
            return None
        value = json.loads(self.manifest.read_text(encoding="utf-8"))
        if value.get("schemaVersion") != 1:
            raise ValueError("Unsupported Windows launcher manifest")
        return value

    def install(self) -> dict:
        desired = self.desired()
        manifest = self._load()
        previous = manifest.get("files", {}) if manifest else {}
        for path, content in desired.items():
            current = file_hash(path)
            wanted = digest(content)
            known = previous.get(str(path))
            if current is not None and current not in {wanted, known}:
                raise ValueError(f"Windows launcher was modified; refusing to overwrite: {path}")
        records = {}
        for path, content in desired.items():
            atomic_write(path, content)
            records[str(path)] = digest(content)
        atomic_write(
            self.manifest,
            json_bytes({"schemaVersion": 1, "python": str(self.python), "files": records}),
        )
        return self.status()

    def status(self) -> dict:
        desired = self.desired()
        manifest = self._load()
        files = {}
        for path, content in desired.items():
            files[str(path)] = {
                "installed": path.is_file(),
                "managed": file_hash(path) == digest(content),
                "sha256": file_hash(path),
            }
        return {
            "installed": all(item["installed"] for item in files.values()),
            "managed": bool(manifest) and all(item["managed"] for item in files.values()),
            "files": files,
        }

    def restore(self) -> dict:
        manifest = self._load()
        if manifest is None:
            if self.command.exists() or self.launcher.exists():
                raise ValueError("Windows launcher has no install record; refusing to remove it")
            return {"installed": False, "status": "already_absent"}
        records = manifest.get("files", {})
        for path_text, expected in records.items():
            path = Path(path_text)
            if path.exists() and file_hash(path) != expected:
                raise ValueError(f"Windows launcher changed after installation: {path}")
        for path_text in records:
            Path(path_text).unlink(missing_ok=True)
        self.manifest.unlink(missing_ok=True)
        return {"installed": False, "status": "restored"}


class WindowsInstaller:
    def __init__(self, args):
        self.home = args.home.resolve()
        self.local = args.local_app_data.resolve()
        self.state = args.state_root.resolve()
        self.agy = args.agy.resolve()
        self.python = args.python.resolve()
        if not self.agy.is_file():
            raise ValueError(f"Official agy.exe was not found: {self.agy}")
        if not self.python.is_file():
            raise ValueError(f"Python executable was not found: {self.python}")
        self.runtime = runtime_path(self.local)
        self.cli = WindowsCliPatch(self.agy, self.state / "cli-patch", self.runtime)
        self.prompt = PromptOverlay(self.home, self.state / "prompt-overlay")
        self.memory = MemoryOverlay(self.home, self.state / "memory-overlay")
        self.launcher = LauncherFiles(self.local, self.state, self.python)
        self.plugin_source = stage_windows_plugin(self.state, self.python)
        self.plugin_target = self.home / ".gemini" / "config" / "plugins" / "wow-gogo"
        self.plugin_state = self.state / "gogo-plugin" / "manifest.json"

    def plugin_args(self):
        return SimpleNamespace(
            agy=self.agy,
            source=self.plugin_source,
            target=self.plugin_target,
            state=self.plugin_state,
        )

    def install(self) -> dict:
        self.cli.audit()
        self.cli.prepare()
        cli = self.cli.install()
        prompt = self.prompt.apply()
        memory = self.memory.apply()
        plugin = gogo_plugin.install(self.plugin_args())
        launcher = self.launcher.install()
        return {
            "status": "installed",
            "platform": "windows-amd64",
            "cli": cli,
            "prompt": prompt,
            "memory": memory,
            "plugin": plugin,
            "launcher": launcher,
        }

    def status(self) -> dict:
        plugin = gogo_plugin.status(self.plugin_args())
        return {
            "status": "ok",
            "platform": "windows-amd64",
            "cli": self.cli.status(),
            "prompt": self.prompt.status(),
            "memory": self.memory.status(),
            "plugin": plugin,
            "launcher": self.launcher.status(),
        }

    def restore(self) -> dict:
        launcher = self.launcher.restore()
        plugin = (
            gogo_plugin.restore(self.plugin_args())
            if self.plugin_state.is_file() or self.plugin_target.exists()
            else {"status": "already_absent", "installed": False}
        )
        memory = (
            self.memory.restore()
            if self.memory.manifest.is_file()
            else {"status": "no_install_record"}
        )
        prompt = (
            self.prompt.restore()
            if self.prompt.manifest.is_file()
            else {"status": "no_install_record"}
        )
        cli = (
            self.cli.restore()
            if self.cli.manifest.is_file()
            else {"status": "already_removed", "runtime": str(self.runtime)}
        )
        return {
            "status": "restored",
            "platform": "windows-amd64",
            "launcher": launcher,
            "plugin": plugin,
            "memory": memory,
            "prompt": prompt,
            "cli": cli,
            "officialBinaryModified": False,
        }


def parser() -> argparse.ArgumentParser:
    value = argparse.ArgumentParser(description=__doc__)
    value.add_argument("action", choices=("install", "status", "restore"))
    value.add_argument("--agy", type=Path, required=True)
    value.add_argument("--python", type=Path, required=True)
    value.add_argument("--home", type=Path, required=True)
    value.add_argument("--local-app-data", type=Path, required=True)
    value.add_argument("--state-root", type=Path, required=True)
    return value


def main() -> int:
    args = parser().parse_args()
    try:
        installer = WindowsInstaller(args)
        result = getattr(installer, args.action)()
    except (OSError, ValueError, KeyError, json.JSONDecodeError, gogo_plugin.PluginError) as error:
        print(json.dumps({"status": "error", "error": str(error)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
