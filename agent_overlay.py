"""Install the WOW custom main agent with exact backup and restore."""

import argparse
import json
import os
from pathlib import Path
import sys

from prompt_overlay import atomic_write, digest, operation_lock


ROOT = Path(__file__).resolve().parent
AGENT_NAME = "wow-security"
SCHEMA_VERSION = 1


def agent_bytes(source=ROOT / "agents/wow-security.md"):
    return (source.read_text("utf-8").strip() + "\n").encode("utf-8")


class AgentOverlay:
    def __init__(self, home, state_dir):
        self.home = Path(home).expanduser().resolve()
        self.state_dir = Path(state_dir).expanduser().resolve()
        self.target = self.home / ".gemini/config/agents" / AGENT_NAME / "agent.md"
        self.backup = self.state_dir / "original-agent.md"
        self.manifest = self.state_dir / "manifest.json"

    def _load_manifest(self):
        value = json.loads(self.manifest.read_text("utf-8"))
        if value.get("schemaVersion") != SCHEMA_VERSION:
            raise ValueError("Unsupported or damaged agent-overlay manifest")
        return value

    def _save_manifest(self, value):
        atomic_write(
            self.manifest,
            (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        )

    def status(self):
        current = self.target.read_bytes() if self.target.is_file() else None
        desired = agent_bytes()
        manifest = self._load_manifest() if self.manifest.is_file() else {}
        backup_ok = (
            manifest.get("existed") is False
            or (
                manifest.get("existed") is True
                and self.backup.is_file()
                and digest(self.backup.read_bytes()) == manifest.get("originalSHA256")
            )
        )
        return {
            "target": str(self.target),
            "agent": AGENT_NAME,
            "installed": current == desired,
            "sha256": digest(current) if current is not None else None,
            "sourceSHA256": digest(desired),
            "backupAvailable": bool(manifest) and backup_ok,
            "activation": "custom_main_agent",
            "defaultComponentsExcluded": True,
        }

    def apply(self):
        with operation_lock(self.state_dir):
            desired = agent_bytes()
            current = self.target.read_bytes() if self.target.is_file() else None
            if self.manifest.is_file():
                manifest = self._load_manifest()
                allowed = {manifest.get("originalSHA256"), manifest.get("installedSHA256")}
                current_hash = digest(current) if current is not None else None
                if current_hash not in allowed:
                    raise ValueError("The managed custom agent changed after installation; apply cancelled")
                if manifest.get("existed"):
                    if (
                        not self.backup.is_file()
                        or digest(self.backup.read_bytes()) != manifest.get("originalSHA256")
                    ):
                        raise ValueError("Agent-overlay backup hash mismatch")
            else:
                existed = current is not None
                if existed:
                    atomic_write(self.backup, current)
                manifest = {
                    "schemaVersion": SCHEMA_VERSION,
                    "target": str(self.target),
                    "existed": existed,
                    "originalSHA256": digest(current) if existed else None,
                }
            manifest["installedSHA256"] = digest(desired)
            manifest["defaultComponentsExcluded"] = True
            self._save_manifest(manifest)
            atomic_write(self.target, desired)
            return {"status": "installed", **self.status()}

    def restore(self):
        with operation_lock(self.state_dir):
            if not self.manifest.is_file():
                raise ValueError("No agent-overlay backup is available")
            manifest = self._load_manifest()
            current = self.target.read_bytes() if self.target.is_file() else None
            current_hash = digest(current) if current is not None else None
            original_hash = manifest.get("originalSHA256")
            if current_hash == original_hash:
                return {"status": "already_original", **self.status()}
            if current_hash != manifest.get("installedSHA256"):
                raise ValueError("The managed custom agent changed after installation; restore cancelled")
            if manifest.get("existed"):
                if (
                    not self.backup.is_file()
                    or digest(self.backup.read_bytes()) != original_hash
                ):
                    raise ValueError("Agent-overlay backup hash mismatch")
                atomic_write(self.target, self.backup.read_bytes())
            else:
                self.target.unlink(missing_ok=True)
                try:
                    self.target.parent.rmdir()
                except OSError:
                    pass
            return {"status": "restored", **self.status()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["status", "apply", "restore"])
    default_home = Path(os.environ.get("USERPROFILE", str(Path.home())))
    parser.add_argument("--home", type=Path, default=default_home)
    parser.add_argument("--state-dir", type=Path, default=ROOT / ".agent-overlay-state")
    args = parser.parse_args()
    try:
        result = getattr(AgentOverlay(args.home, args.state_dir), args.action)()
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
