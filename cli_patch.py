"""Build a reviewed, Guardian-preserving private Antigravity CLI runtime.

The official ``agy`` binary is never modified. This module validates one
complete Linux amd64 release, verifies that its local Guardian entry points are
still intact, and writes a byte-identical versioned runtime for ``wow-agy``.
Response-filter relaxation is selected independently by the launcher; account
entitlements, quotas, and server-side policy remain controlled by Google.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import sys

import patch as common


ROOT = Path(__file__).resolve().parent
VERSION = "1.5.30"
PLATFORM = "linux-amd64"
REVIEWED_ORIGINAL_SHA256 = "54665b3dac7445b08a0c2807e6db12de03ff5872e3d3adb59f8a0a8b1ead9c78"
GO_PCLNTAB_MAGIC = b"\xf1\xff\xff\xff\x00\x00\x01\x08"
FIRST_GO_SYMBOL = "internal/abi.(*RegArgs).Dump"
FIRST_GO_PREFIX = bytes.fromhex("4c8d6424884d3b66100f864a02000055")

LEGACY_PATCHED_SHA256 = "581201a09f98121a6ca8ad93a2008c2102a92d68ca1a027de506f3d28302d7ee"
SAFETY_OVERRIDE_ENV = b"AGY_CLI_DISABLE_SAFETY_FILTERING"
SAFETY_OVERRIDE_SYMBOL = (
    "google3/third_party/jetski/cli/backend/"
    "backend.applyDisableSafetyFilteringOverride"
)


def _guardian(symbol, expected, category, effect):
    return {
        "symbol": symbol,
        "expected": bytes.fromhex(expected),
        "category": category,
        "effect": effect,
    }


REVIEWED_GUARDIANS = (
    _guardian(
        "google3/third_party/jetski/cortex/config/config.PolicyGuardianEnabled",
        "493b66107659554889e54883ec284889",
        "policy_guardian",
        "Registers local PolicyGuardian hooks and evaluators",
    ),
    _guardian(
        "google3/gdm/security/agi_control/agent_monitoring/monitors/go/core/core.IsMonitorEnabled",
        "493b66100f86ab000000554889e54883",
        "agent_monitoring",
        "Keeps the independent local monitor runtime available",
    ),
    _guardian(
        "google3/third_party/jetski/cortex/policyguardian/policyguardian.(*Guardian).FailOpenOnError",
        "0fb680f0000000c3cccccccccccccccc",
        "policy_guardian",
        "Preserves the reviewed fail-open policy instead of forcing it on",
    ),
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def _u16(data, offset):
    return struct.unpack_from("<H", data, offset)[0]


def _u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def _i32(data, offset):
    return struct.unpack_from("<i", data, offset)[0]


def _u64(data, offset):
    return struct.unpack_from("<Q", data, offset)[0]


def _cstring(data, start, limit, label):
    if not (0 <= start < len(data)):
        raise ValueError(f"{label} is outside the file")
    end = data.find(b"\0", start, min(len(data), start + limit))
    if end < 0:
        raise ValueError(f"Unterminated {label}")
    return data[start:end].decode("utf-8", "strict")


def parse_elf(data):
    if len(data) < 64 or data[:4] != b"\x7fELF":
        raise ValueError("agy is not an ELF executable")
    if data[4] != 2 or data[5] != 1 or _u16(data, 18) != 62:
        raise ValueError("Expected a little-endian ELF64 x86-64 executable")
    section_offset = _u64(data, 40)
    section_entry_size = _u16(data, 58)
    section_count = _u16(data, 60)
    names_index = _u16(data, 62)
    if section_entry_size < 64 or not section_count or names_index >= section_count:
        raise ValueError("Invalid ELF section table")
    if section_offset + section_entry_size * section_count > len(data):
        raise ValueError("ELF section table is outside the file")

    def section(index):
        cursor = section_offset + index * section_entry_size
        return {
            "nameOffset": _u32(data, cursor),
            "type": _u32(data, cursor + 4),
            "flags": _u64(data, cursor + 8),
            "address": _u64(data, cursor + 16),
            "offset": _u64(data, cursor + 24),
            "size": _u64(data, cursor + 32),
        }

    name_section = section(names_index)
    names_start = name_section["offset"]
    names_end = names_start + name_section["size"]
    if names_end > len(data):
        raise ValueError("ELF section-name table is outside the file")
    sections = {}
    for index in range(section_count):
        value = section(index)
        if value["offset"] + value["size"] > len(data) and value["type"] != 8:
            raise ValueError("ELF section is outside the file")
        name_position = names_start + value["nameOffset"]
        if not (names_start <= name_position < names_end):
            raise ValueError("ELF section name is outside the name table")
        name_end = data.find(b"\0", name_position, names_end)
        if name_end < 0:
            raise ValueError("Unterminated ELF section name")
        name = data[name_position:name_end].decode("ascii", "strict")
        sections[name] = value
    if ".text" not in sections:
        raise ValueError("ELF executable has no .text section")
    return {"sections": sections}


def find_pclntab(data):
    positions = []
    cursor = 0
    while True:
        cursor = data.find(GO_PCLNTAB_MAGIC, cursor)
        if cursor < 0:
            break
        positions.append(cursor)
        cursor += 1
    if len(positions) != 1:
        raise ValueError(f"Expected one Go pclntab, found {len(positions)}")
    base = positions[0]
    if base + 72 > len(data):
        raise ValueError("Truncated Go pclntab header")
    function_count = _u64(data, base + 8)
    name_table = base + _u64(data, base + 32)
    function_table = base + _u64(data, base + 64)
    if not (0 < function_count <= 1_000_000):
        raise ValueError("Implausible Go function count")
    if not (base <= name_table < len(data)):
        raise ValueError("Go function-name table is outside the file")
    if function_table + (function_count + 1) * 8 > len(data):
        raise ValueError("Go function table is outside the file")
    return {
        "base": base,
        "functionCount": function_count,
        "nameTable": name_table,
        "functionTable": function_table,
    }


def _function_name(data, pcln, index):
    table = pcln["functionTable"]
    function_offset = _u32(data, table + index * 8 + 4)
    record = table + function_offset
    if record + 8 > len(data):
        raise ValueError("Go function record is outside the file")
    name_start = pcln["nameTable"] + _i32(data, record + 4)
    if not (pcln["base"] <= name_start < len(data)):
        raise ValueError("Go function name is outside the file")
    return _cstring(data, name_start, 32_768, "Go function name")


def find_go_text_base(data, elf, pcln):
    table = pcln["functionTable"]
    if _u32(data, table) != 0 or _function_name(data, pcln, 0) != FIRST_GO_SYMBOL:
        raise ValueError("Go text-base anchor differs from the reviewed release")
    text = elf["sections"][".text"]
    search_start = text["offset"]
    search_end = min(search_start + 4096, search_start + text["size"])
    positions = []
    cursor = search_start
    while True:
        cursor = data.find(FIRST_GO_PREFIX, cursor, search_end)
        if cursor < 0:
            break
        positions.append(cursor)
        cursor += 1
    if len(positions) != 1:
        raise ValueError(f"Expected one reviewed Go text-base anchor, found {len(positions)}")
    file_offset = positions[0]
    return {
        "fileOffset": file_offset,
        "virtualAddress": text["address"] + file_offset - text["offset"],
    }


def resolve_go_symbols(data, wanted):
    elf = parse_elf(data)
    pcln = find_pclntab(data)
    text_base = find_go_text_base(data, elf, pcln)
    text = elf["sections"][".text"]
    wanted = set(wanted)
    found = {}
    table = pcln["functionTable"]
    for index in range(pcln["functionCount"]):
        name = _function_name(data, pcln, index)
        if name not in wanted:
            continue
        if name in found:
            raise ValueError(f"Duplicate Go function symbol: {name}")
        entry = _u32(data, table + index * 8)
        next_entry = _u32(data, table + (index + 1) * 8)
        file_offset = text_base["fileOffset"] + entry
        if (
            next_entry <= entry
            or file_offset < text["offset"]
            or file_offset + next_entry - entry > text["offset"] + text["size"]
        ):
            raise ValueError(f"Invalid .text location for Go function: {name}")
        found[name] = {
            "fileOffset": file_offset,
            "virtualAddress": text_base["virtualAddress"] + entry,
            "size": next_entry - entry,
        }
    missing = sorted(wanted - set(found))
    if missing:
        raise ValueError("Missing reviewed Go symbols: " + ", ".join(missing))
    return found, {"elf": elf, "pclntab": pcln, "goTextBase": text_base}


def build_guarded_runtime(original, require_reviewed=True):
    original_hash = digest(original)
    if require_reviewed and original_hash != REVIEWED_ORIGINAL_SHA256:
        raise ValueError(f"agy differs from the reviewed Antigravity CLI {VERSION} binary")
    wanted = [item["symbol"] for item in REVIEWED_GUARDIANS]
    wanted.append(SAFETY_OVERRIDE_SYMBOL)
    symbols, metadata = resolve_go_symbols(original, wanted)
    records = []
    for spec in REVIEWED_GUARDIANS:
        location = symbols[spec["symbol"]]
        offset = location["fileOffset"]
        expected = spec["expected"]
        if original[offset:offset + len(expected)] != expected:
            raise ValueError(f"Guardian function prefix mismatch at 0x{offset:x}: {spec['symbol']}")
        records.append({
            "symbol": spec["symbol"],
            "category": spec["category"],
            "effect": spec["effect"],
            "fileOffset": f"0x{offset:x}",
            "virtualAddress": f"0x{location['virtualAddress']:x}",
            "functionSize": location["size"],
            "reviewedPrefix": expected.hex(),
        })
    if original.count(SAFETY_OVERRIDE_ENV) != 1:
        raise ValueError("Reviewed safety-filter override marker is missing or ambiguous")
    details = {
        "target": "agy guarded private runtime",
        "version": VERSION,
        "platform": PLATFORM,
        "originalSHA256": original_hash,
        "runtimeSHA256": original_hash,
        "changedByteCount": 0,
        "functionCount": 0,
        "reviewedGuardianFunctionCount": len(records),
        "goFunctionCount": metadata["pclntab"]["functionCount"],
        "pclntabFileOffset": f"0x{metadata['pclntab']['base']:x}",
        "goTextFileOffset": f"0x{metadata['goTextBase']['fileOffset']:x}",
        "patches": [],
        "reviewedGuardianFunctions": records,
        "guardianProtectionsPreserved": True,
        "safetyFilteringOverrideAvailable": True,
        "safetyFilteringOverrideSymbol": SAFETY_OVERRIDE_SYMBOL,
        "officialBinaryModified": False,
        "serverPolicyChanged": False,
    }
    return original, details


def default_source():
    found = shutil.which("agy")
    return Path(found) if found else Path.home() / ".local/bin/agy"


def default_runtime():
    name = f"wow-agy-{VERSION}-{REVIEWED_ORIGINAL_SHA256[:12]}"
    return Path.home() / ".local/libexec" / name / "agy"


class CliPatch:
    def __init__(self, source, state_root, runtime):
        self.source = Path(source).expanduser().resolve()
        self.state_root = Path(state_root).expanduser().resolve()
        self.state_dir = self.state_root / f"{VERSION}-{PLATFORM}"
        self.prepared = self.state_dir / "prepared-agy"
        self.manifest = self.state_dir / "manifest.json"
        self.runtime = Path(runtime).expanduser().resolve()
        if not self.source.is_file():
            raise ValueError(f"Official agy binary was not found: {self.source}")

    def _load_manifest(self):
        value = json.loads(self.manifest.read_text("utf-8"))
        if value.get("version") != VERSION or value.get("platform") != PLATFORM:
            raise ValueError("Unsupported or damaged CLI runtime manifest")
        return value

    def audit(self):
        original = self.source.read_bytes()
        _, details = build_guarded_runtime(original)
        return {"status": "audited", **details}

    def prepare(self):
        with common.operation_lock(self.state_root):
            original = self.source.read_bytes()
            runtime, details = build_guarded_runtime(original)
            common.atomic_write(self.prepared, runtime)
            os.chmod(self.prepared, 0o755)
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
                raise ValueError("Official agy changed after prepare; installation was cancelled")
            if not self.prepared.is_file():
                raise ValueError("Prepared private runtime is missing")
            prepared = self.prepared.read_bytes()
            expected, details = build_guarded_runtime(original)
            if prepared != expected or digest(prepared) != manifest.get("runtimeSHA256"):
                raise ValueError("Prepared private runtime hash mismatch")
            if details["reviewedGuardianFunctions"] != manifest.get("reviewedGuardianFunctions"):
                raise ValueError("CLI runtime manifest differs from the reviewed Guardian set")
            if self.runtime.is_file():
                current_hash = digest(self.runtime.read_bytes())
                if current_hash == manifest["runtimeSHA256"]:
                    return {"status": "already_installed", "runtime": str(self.runtime), "sha256": current_hash}
                if current_hash != LEGACY_PATCHED_SHA256:
                    raise ValueError("Private runtime contains an unknown build; installation was cancelled")
                status = "migrated_guardian_restored"
            else:
                status = "installed"
            common.atomic_write(self.runtime, prepared)
            os.chmod(self.runtime, 0o755)
            return {
                "status": status,
                "runtime": str(self.runtime),
                "sha256": digest(self.runtime.read_bytes()),
                "guardianProtectionsPreserved": True,
                "officialBinaryModified": False,
            }

    def restore(self):
        with common.operation_lock(self.state_root):
            manifest = self._load_manifest()
            if not self.runtime.exists():
                return {"status": "already_removed", "runtime": str(self.runtime)}
            managed_hashes = {manifest.get("runtimeSHA256"), LEGACY_PATCHED_SHA256}
            if not self.runtime.is_file() or digest(self.runtime.read_bytes()) not in managed_hashes:
                raise ValueError("Private runtime changed after installation; removal was cancelled")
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
            "guardianProtectionsPreserved": runtime_hash == REVIEWED_ORIGINAL_SHA256,
            "legacyGuardianPatchDetected": runtime_hash == LEGACY_PATCHED_SHA256,
            "changedByteCount": manifest.get("changedByteCount", 0),
            "officialBinaryModified": False,
            "serverPolicyChanged": False,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["status", "audit", "prepare", "install", "restore"])
    parser.add_argument("--agy", type=Path, default=default_source())
    parser.add_argument("--state-dir", type=Path, default=ROOT / ".cli-patch-state")
    parser.add_argument("--runtime", type=Path, default=default_runtime())
    args = parser.parse_args()
    try:
        result = getattr(CliPatch(args.agy, args.state_dir, args.runtime), args.action)()
    except (OSError, ValueError, KeyError, json.JSONDecodeError, struct.error) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
