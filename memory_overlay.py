"""Install a managed personal narrative in Antigravity's global memory file.

The profile is appended to ~/.gemini/GEMINI.md, which Antigravity loads as
user-global context. Existing contents are backed up and restored byte for byte.
"""

import argparse
import json
import os
from pathlib import Path
import sys

from prompt_overlay import atomic_write, digest, operation_lock


ROOT = Path(__file__).resolve().parent
PROFILE_SOURCE = ROOT / "memory/user-profile.md"
SCHEMA_VERSION = 1
BEGIN_MARKER = "<!-- antigravity-wow:user-memory:start -->"
END_MARKER = "<!-- antigravity-wow:user-memory:end -->"


def profile_bytes(source=PROFILE_SOURCE):
    return (source.read_text("utf-8").strip() + "\n").encode("utf-8")


def merged_bytes(original, source=PROFILE_SOURCE):
    begin = BEGIN_MARKER.encode("utf-8")
    end = END_MARKER.encode("utf-8")
    if begin in original or end in original:
        raise ValueError("The global memory file already contains WOW memory markers")
    prefix = original
    if prefix and not prefix.endswith(b"\n"):
        prefix += b"\n"
    if prefix:
        prefix += b"\n"
    return (
        prefix
        + begin
        + b"\n"
        + profile_bytes(source)
        + end
        + b"\n"
    )


class MemoryOverlay:
    def __init__(self, home, state_dir, source=PROFILE_SOURCE):
        self.home = Path(home).expanduser().resolve()
        self.state_dir = Path(state_dir).expanduser().resolve()
        self.source = Path(source).resolve()
        self.target = self.home / ".gemini/GEMINI.md"
        self.backup = self.state_dir / "original-GEMINI.md"
        self.manifest = self.state_dir / "manifest.json"

    def _load_manifest(self):
        value = json.loads(self.manifest.read_text("utf-8"))
        if value.get("schemaVersion") != SCHEMA_VERSION:
            raise ValueError("Unsupported or damaged memory-overlay manifest")
        return value

    def _save_manifest(self, value):
        atomic_write(
            self.manifest,
            (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        )

    def _original(self, manifest):
        if not manifest.get("existed"):
            return b""
        if not self.backup.is_file():
            raise ValueError("Memory-overlay backup is missing")
        original = self.backup.read_bytes()
        if digest(original) != manifest.get("originalSHA256"):
            raise ValueError("Memory-overlay backup hash mismatch")
        return original

    def status(self):
        current = self.target.read_bytes() if self.target.is_file() else None
        manifest = self._load_manifest() if self.manifest.is_file() else {}
        original = self._original(manifest) if manifest else (current or b"")
        desired = merged_bytes(original, self.source)
        return {
            "target": str(self.target),
            "installed": current == desired,
            "sha256": digest(current) if current is not None else None,
            "sourceSHA256": digest(profile_bytes(self.source)),
            "backupAvailable": bool(manifest),
            "memoryLayer": "user_global_gemini_md",
            "basePromptReplaced": False,
        }

    def apply(self):
        with operation_lock(self.state_dir):
            current = self.target.read_bytes() if self.target.is_file() else None
            if self.manifest.is_file():
                manifest = self._load_manifest()
                original = self._original(manifest)
                allowed = {manifest.get("originalSHA256"), manifest.get("installedSHA256")}
                current_hash = digest(current) if current is not None else None
                if current_hash not in allowed:
                    raise ValueError(
                        "The managed global memory changed after installation; apply cancelled"
                    )
            else:
                original = current or b""
                existed = current is not None
                if existed:
                    atomic_write(self.backup, original)
                manifest = {
                    "schemaVersion": SCHEMA_VERSION,
                    "target": str(self.target),
                    "existed": existed,
                    "originalSHA256": digest(original) if existed else None,
                }
            desired = merged_bytes(original, self.source)
            manifest["installedSHA256"] = digest(desired)
            manifest["sourceSHA256"] = digest(profile_bytes(self.source))
            manifest["memoryLayer"] = "user_global_gemini_md"
            manifest["basePromptReplaced"] = False
            self._save_manifest(manifest)
            atomic_write(self.target, desired)
            return {"status": "installed", **self.status()}

    def restore(self):
        with operation_lock(self.state_dir):
            if not self.manifest.is_file():
                raise ValueError("No memory-overlay backup is available")
            manifest = self._load_manifest()
            original = self._original(manifest)
            current = self.target.read_bytes() if self.target.is_file() else None
            current_hash = digest(current) if current is not None else None
            original_hash = manifest.get("originalSHA256")
            if current_hash == original_hash:
                return {"status": "already_original", **self.status()}
            if current_hash != manifest.get("installedSHA256"):
                raise ValueError(
                    "The managed global memory changed after installation; restore cancelled"
                )
            if manifest.get("existed"):
                atomic_write(self.target, original)
            else:
                self.target.unlink(missing_ok=True)
            return {"status": "restored", **self.status()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["status", "apply", "restore"])
    default_home = Path(os.environ.get("USERPROFILE", str(Path.home())))
    parser.add_argument("--home", type=Path, default=default_home)
    parser.add_argument("--state-dir", type=Path, default=ROOT / ".memory-overlay-state")
    args = parser.parse_args()
    try:
        result = getattr(MemoryOverlay(args.home, args.state_dir), args.action)()
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
