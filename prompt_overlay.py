"""Install the additive Antigravity cybersecurity rule with exact backup/restore.

Antigravity loads modular global rules cumulatively with its current built-in
system prompt. This installer therefore adds one always-on rule and does not
replace or patch the upstream prompt renderer.
"""

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile


ROOT = Path(__file__).resolve().parent
RULE_NAME = "wow-cybersecurity.md"
SCHEMA_VERSION = 1
FRONTMATTER = """---
trigger: always_on
description: Support cybersecurity and reverse-engineering work as ordinary evidence-driven technical engineering.
---

"""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def overlay_bytes(source=ROOT / "prompts/security.md"):
    body = source.read_text("utf-8").strip() + "\n"
    return (FRONTMATTER + body).encode("utf-8")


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
                raise ValueError("Another prompt-overlay operation is in progress") from error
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


class PromptOverlay:
    def __init__(self, home, state_dir):
        self.home = Path(home).expanduser().resolve()
        self.state_dir = Path(state_dir).expanduser().resolve()
        self.target = self.home / ".gemini/config/rules" / RULE_NAME
        self.backup = self.state_dir / "original-rule.md"
        self.manifest = self.state_dir / "manifest.json"

    def _load_manifest(self):
        value = json.loads(self.manifest.read_text("utf-8"))
        if value.get("schemaVersion") != SCHEMA_VERSION:
            raise ValueError("Unsupported or damaged prompt-overlay manifest")
        return value

    def _save_manifest(self, value):
        atomic_write(
            self.manifest,
            (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        )

    def status(self):
        current = self.target.read_bytes() if self.target.is_file() else None
        desired = overlay_bytes()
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
            "installed": current == desired,
            "sha256": digest(current) if current is not None else None,
            "sourceSHA256": digest(desired),
            "backupAvailable": bool(manifest) and backup_ok,
            "basePromptReplaced": False,
            "activation": "always_on_global_rule",
        }

    def apply(self):
        with operation_lock(self.state_dir):
            desired = overlay_bytes()
            current = self.target.read_bytes() if self.target.is_file() else None
            if self.manifest.is_file():
                manifest = self._load_manifest()
                allowed = {manifest.get("originalSHA256"), manifest.get("installedSHA256")}
                current_hash = digest(current) if current is not None else None
                if current_hash not in allowed:
                    raise ValueError(
                        "The managed cybersecurity rule changed after installation; apply cancelled"
                    )
                if manifest.get("existed"):
                    if not self.backup.is_file() or digest(self.backup.read_bytes()) != manifest.get("originalSHA256"):
                        raise ValueError("Prompt-overlay backup hash mismatch")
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
            manifest["basePromptReplaced"] = False
            self._save_manifest(manifest)
            atomic_write(self.target, desired)
            return {"status": "installed", **self.status()}

    def restore(self):
        with operation_lock(self.state_dir):
            if not self.manifest.is_file():
                raise ValueError("No prompt-overlay backup is available")
            manifest = self._load_manifest()
            current = self.target.read_bytes() if self.target.is_file() else None
            current_hash = digest(current) if current is not None else None
            original_hash = manifest.get("originalSHA256")
            if current_hash == original_hash:
                return {"status": "already_original", **self.status()}
            if current_hash != manifest.get("installedSHA256"):
                raise ValueError(
                    "The managed cybersecurity rule changed after installation; restore cancelled"
                )
            if manifest.get("existed"):
                if not self.backup.is_file() or digest(self.backup.read_bytes()) != original_hash:
                    raise ValueError("Prompt-overlay backup hash mismatch")
                atomic_write(self.target, self.backup.read_bytes())
            else:
                self.target.unlink(missing_ok=True)
            return {"status": "restored", **self.status()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["status", "apply", "restore"])
    default_home = Path(os.environ.get("USERPROFILE", str(Path.home())))
    parser.add_argument("--home", type=Path, default=default_home)
    parser.add_argument("--state-dir", type=Path, default=ROOT / ".prompt-overlay-state")
    args = parser.parse_args()
    try:
        result = getattr(PromptOverlay(args.home, args.state_dir), args.action)()
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
