"""Build a reviewed, selectively relaxed Windows Antigravity CLI runtime.

The official ``agy.exe`` is never modified. This module validates the complete
Windows x64 1.6.4 release and changes only the ``recon`` and
``remote_code_exec`` PolicyGuardian coverage getters in a private copy.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import sys

import binary_patch
import cli_patch
import patch as common


ROOT = Path(__file__).resolve().parent
VERSION = "1.6.4"
PLATFORM = "windows-amd64"
REVIEWED_ORIGINAL_SHA256 = "a96005a611213c9136a0d54c3b842076c2ee93ee7fd40455e24bd84da1203018"
REVIEWED_ORIGINAL_SHA512 = (
    "23a63ac81eac53b55b62f41638b684a38c80a961a875999e71a14279e6e33858"
    "2264a270c1fa09871006522839c3af8dd1e22a980f14e6e6728c90fced14bb2c"
)

REVIEWED_GUARDIANS = cli_patch.REVIEWED_GUARDIANS
SELECTIVE_COVERAGE_PATCHES = cli_patch.SELECTIVE_COVERAGE_PATCHES
PRESERVED_COVERAGE = cli_patch.PRESERVED_COVERAGE
SAFETY_OVERRIDE_ENV = cli_patch.SAFETY_OVERRIDE_ENV
SAFETY_OVERRIDE_SYMBOL = cli_patch.SAFETY_OVERRIDE_SYMBOL


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def resolve_go_symbols(data: bytes, wanted):
    return binary_patch.resolve_go_symbols(data, wanted)


def build_guarded_runtime(original: bytes, require_reviewed: bool = True):
    original_hash = digest(original)
    if require_reviewed and original_hash != REVIEWED_ORIGINAL_SHA256:
        raise ValueError(f"agy.exe differs from the reviewed Antigravity CLI {VERSION} binary")

    wanted = [item["symbol"] for item in REVIEWED_GUARDIANS]
    wanted.extend(item["symbol"] for item in SELECTIVE_COVERAGE_PATCHES)
    wanted.append(SAFETY_OVERRIDE_SYMBOL)
    symbols, metadata = resolve_go_symbols(original, wanted)

    guardian_records = []
    for spec in REVIEWED_GUARDIANS:
        location = symbols[spec["symbol"]]
        offset = location["fileOffset"]
        expected = spec["expected"]
        if original[offset : offset + len(expected)] != expected:
            raise ValueError(
                f"Guardian function prefix mismatch at 0x{offset:x}: {spec['symbol']}"
            )
        guardian_records.append(
            {
                "symbol": spec["symbol"],
                "category": spec["category"],
                "effect": spec["effect"],
                "fileOffset": f"0x{offset:x}",
                "virtualAddress": f"0x{location['virtualAddress']:x}",
                "functionSize": location["size"],
                "reviewedPrefix": expected.hex(),
            }
        )

    if original.count(SAFETY_OVERRIDE_ENV) != 1:
        raise ValueError("Reviewed safety-filter override marker is missing or ambiguous")

    runtime = bytearray(original)
    patch_records = []
    changed_offsets = []
    for spec in SELECTIVE_COVERAGE_PATCHES:
        location = symbols[spec["symbol"]]
        offset = location["fileOffset"]
        expected = spec["expected"]
        replacement = spec["replacement"]
        if original[offset : offset + len(expected)] != expected:
            raise ValueError(
                f"Coverage getter prefix mismatch at 0x{offset:x}: {spec['symbol']}"
            )
        before = original[offset : offset + len(replacement)]
        runtime[offset : offset + len(replacement)] = replacement
        changed_offsets.extend(
            offset + index
            for index, (old, new) in enumerate(zip(before, replacement))
            if old != new
        )
        patch_records.append(
            {
                "area": spec["area"],
                "symbol": spec["symbol"],
                "fileOffset": f"0x{offset:x}",
                "virtualAddress": f"0x{location['virtualAddress']:x}",
                "functionSize": location["size"],
                "reviewedPrefix": expected.hex(),
                "originalBytes": before.hex(),
                "replacementBytes": replacement.hex(),
                "effect": "Ignore configured coverage and use the reviewed disabled unset default",
                "unsetDefault": spec["unsetDefault"],
            }
        )

    runtime = bytes(runtime)
    if len(set(changed_offsets)) != len(changed_offsets):
        raise ValueError("Selective coverage patches overlap")
    resolve_go_symbols(runtime, wanted)
    actual_changed = [
        index for index, (old, new) in enumerate(zip(original, runtime)) if old != new
    ]
    if actual_changed != sorted(changed_offsets):
        raise ValueError("Runtime changed outside the reviewed coverage getters")

    details = {
        "target": "agy.exe WOW private runtime",
        "version": VERSION,
        "platform": PLATFORM,
        "originalSHA256": original_hash,
        "originalSHA512": hashlib.sha512(original).hexdigest(),
        "runtimeSHA256": digest(runtime),
        "changedByteCount": len(actual_changed),
        "functionCount": len(patch_records),
        "reviewedGuardianFunctionCount": len(guardian_records),
        "goFunctionCount": metadata["pclntab"]["functionCount"],
        "pclntabFileOffset": f"0x{metadata['pclntab']['base']:x}",
        "patches": patch_records,
        "reviewedGuardianFunctions": guardian_records,
        "selectivelyDisabledCoverage": [item["area"] for item in patch_records],
        "preservedCoverage": list(PRESERVED_COVERAGE),
        "guardianRuntimePreserved": True,
        "retainedGuardianProtectionsPreserved": True,
        "safetyFilteringOverrideAvailable": True,
        "safetyFilteringOverrideSymbol": SAFETY_OVERRIDE_SYMBOL,
        "officialBinaryModified": False,
        "serverPolicyChanged": False,
    }
    return runtime, details


def default_source() -> Path:
    found = shutil.which("agy.exe") or shutil.which("agy")
    if found:
        return Path(found)
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / "agy" / "bin" / "agy.exe"
    return Path.home() / "AppData" / "Local" / "agy" / "bin" / "agy.exe"


def default_runtime() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    root = Path(local) if local else Path.home() / "AppData" / "Local"
    name = f"wow-agy-{VERSION}-{REVIEWED_ORIGINAL_SHA256[:12]}"
    return root / "agy" / "wow" / name / "agy.exe"


class WindowsCliPatch:
    def __init__(self, source, state_root, runtime):
        self.source = Path(source).expanduser().resolve()
        self.state_root = Path(state_root).expanduser().resolve()
        self.state_dir = self.state_root / f"{VERSION}-{PLATFORM}"
        self.prepared = self.state_dir / "prepared-agy.exe"
        self.manifest = self.state_dir / "manifest.json"
        self.runtime = Path(runtime).expanduser().resolve()
        if not self.source.is_file():
            raise ValueError(f"Official agy.exe was not found: {self.source}")

    def _load_manifest(self):
        value = json.loads(self.manifest.read_text("utf-8"))
        if value.get("version") != VERSION or value.get("platform") != PLATFORM:
            raise ValueError("Unsupported or damaged Windows CLI runtime manifest")
        return value

    def audit(self):
        _, details = build_guarded_runtime(self.source.read_bytes())
        return {"status": "audited", **details}

    def prepare(self):
        with common.operation_lock(self.state_root):
            original = self.source.read_bytes()
            runtime, details = build_guarded_runtime(original)
            common.atomic_write(self.prepared, runtime)
            manifest = {
                **details,
                "source": str(self.source),
                "runtime": str(self.runtime),
                "patchSourceSHA256": digest(Path(__file__).read_bytes()),
            }
            common.atomic_write(
                self.manifest,
                (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
            )
            return {"status": "prepared", **manifest}

    def install(self):
        with common.operation_lock(self.state_root):
            manifest = self._load_manifest()
            original = self.source.read_bytes()
            if digest(original) != REVIEWED_ORIGINAL_SHA256:
                raise ValueError("Official agy.exe changed after prepare; installation was cancelled")
            if not self.prepared.is_file():
                raise ValueError("Prepared private Windows runtime is missing")
            prepared = self.prepared.read_bytes()
            expected, details = build_guarded_runtime(original)
            if prepared != expected or digest(prepared) != manifest.get("runtimeSHA256"):
                raise ValueError("Prepared private Windows runtime hash mismatch")
            if details["reviewedGuardianFunctions"] != manifest.get("reviewedGuardianFunctions"):
                raise ValueError("Windows CLI manifest differs from the reviewed Guardian set")
            if self.runtime.is_file():
                current_hash = digest(self.runtime.read_bytes())
                if current_hash == manifest["runtimeSHA256"]:
                    return {
                        "status": "already_installed",
                        "runtime": str(self.runtime),
                        "sha256": current_hash,
                    }
                raise ValueError("Private Windows runtime contains an unknown build")
            common.atomic_write(self.runtime, prepared)
            return {
                "status": "installed",
                "runtime": str(self.runtime),
                "sha256": digest(self.runtime.read_bytes()),
                "selectivelyDisabledCoverage": details["selectivelyDisabledCoverage"],
                "retainedGuardianProtectionsPreserved": True,
                "officialBinaryModified": False,
            }

    def restore(self):
        with common.operation_lock(self.state_root):
            manifest = self._load_manifest()
            if not self.runtime.exists():
                return {"status": "already_removed", "runtime": str(self.runtime)}
            if not self.runtime.is_file():
                raise ValueError("Private Windows runtime path is not a file")
            if digest(self.runtime.read_bytes()) != manifest.get("runtimeSHA256"):
                raise ValueError("Private Windows runtime changed after installation")
            self.runtime.unlink()
            return {
                "status": "removed",
                "runtime": str(self.runtime),
                "officialBinaryModified": False,
            }

    def status(self):
        source_hash = digest(self.source.read_bytes())
        runtime_hash = digest(self.runtime.read_bytes()) if self.runtime.is_file() else None
        manifest = self._load_manifest() if self.manifest.is_file() else {}
        desired_hash = manifest.get("runtimeSHA256")
        return {
            "version": VERSION,
            "platform": PLATFORM,
            "source": str(self.source),
            "sourceSHA256": source_hash,
            "reviewedSource": source_hash == REVIEWED_ORIGINAL_SHA256,
            "runtime": str(self.runtime),
            "runtimeSHA256": runtime_hash,
            "managedRuntime": bool(runtime_hash and runtime_hash == desired_hash),
            "selectivelyDisabledCoverage": manifest.get("selectivelyDisabledCoverage", []),
            "preservedCoverage": manifest.get("preservedCoverage", []),
            "retainedGuardianProtectionsPreserved": bool(
                runtime_hash and runtime_hash == desired_hash
            ),
            "changedByteCount": manifest.get("changedByteCount", 0),
            "officialBinaryModified": False,
            "serverPolicyChanged": False,
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["status", "audit", "prepare", "install", "restore"])
    parser.add_argument("--agy", type=Path, default=default_source())
    parser.add_argument("--state-dir", type=Path, default=ROOT / ".cli-patch-state-windows")
    parser.add_argument("--runtime", type=Path, default=default_runtime())
    args = parser.parse_args()
    try:
        result = getattr(WindowsCliPatch(args.agy, args.state_dir, args.runtime), args.action)()
    except (OSError, ValueError, KeyError, json.JSONDecodeError, struct.error) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
