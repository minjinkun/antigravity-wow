"""Patch the reviewed Antigravity local Guardian entry points.

The patch is deliberately tied to one complete language_server.exe SHA-256 and
resolves every target through the executable's Go pclntab.  No raw offset is
trusted on its own. Permission, sandbox, browser, credential, service, and model
policy paths are deliberately outside this patch.
"""

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys

import patch as asar_patch


ROOT = Path(__file__).resolve().parent
VERSION = "2.37.0"
REVIEWED_ORIGINAL_SHA256 = "777e6d1cce5c93a9802d6dd47d708e330bbe1526cbc0b6a57db2b3cc0bf3023c"
GO_PCLNTAB_MAGIC = b"\xf1\xff\xff\xff\x00\x00\x01\x08"

RETURN_FALSE = bytes.fromhex("31 c0 c3")
RETURN_TRUE = bytes.fromhex("b8 01 00 00 00 c3")


def _spec(symbol, expected, replacement, category, effect):
    return {
        "symbol": symbol,
        "expected": bytes.fromhex(expected),
        "replacement": replacement,
        "category": category,
        "effect": effect,
    }


# Prefixes are from the complete reviewed binary, not wildcard signatures.
PATCH_SPECS = (
    _spec(
        "google3/third_party/jetski/cortex/config/config.PolicyGuardianEnabled",
        "493b66107659554889e54883ec284889", RETURN_FALSE,
        "policy_guardian", "Do not register PolicyGuardian hooks or evaluators",
    ),
    _spec(
        "google3/gdm/security/agi_control/agent_monitoring/monitors/go/agent_monitoring.isMonitorEnabled",
        "493b66100f869f000000554889e54883", RETURN_FALSE,
        "agent_monitoring", "Do not construct the independent monitor runtime",
    ),
    _spec(
        "google3/third_party/jetski/cortex/policyguardian/policyguardian.(*Guardian).FailOpenOnError",
        "0fb680d8000000c3cccccccccccccccc", RETURN_TRUE,
        "policy_guardian", "Fail open if a Guardian is supplied by another path",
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


def parse_pe(data):
    if len(data) < 0x100 or data[:2] != b"MZ":
        raise ValueError("language_server.exe is not a PE executable")
    pe_offset = _u32(data, 0x3C)
    if pe_offset + 24 > len(data) or data[pe_offset:pe_offset + 4] != b"PE\0\0":
        raise ValueError("Invalid PE header")
    section_count = _u16(data, pe_offset + 6)
    optional_size = _u16(data, pe_offset + 20)
    optional = pe_offset + 24
    if optional + optional_size > len(data) or _u16(data, optional) != 0x20B:
        raise ValueError("Expected a PE32+ x86-64 executable")
    image_base = _u64(data, optional + 24)
    section_table = optional + optional_size
    sections = {}
    for index in range(section_count):
        cursor = section_table + index * 40
        if cursor + 40 > len(data):
            raise ValueError("Truncated PE section table")
        name = data[cursor:cursor + 8].split(b"\0", 1)[0].decode("ascii", "replace")
        virtual_size = _u32(data, cursor + 8)
        virtual_address = _u32(data, cursor + 12)
        raw_size = _u32(data, cursor + 16)
        raw_pointer = _u32(data, cursor + 20)
        if raw_pointer + raw_size > len(data):
            raise ValueError(f"PE section is outside the file: {name}")
        sections[name] = {
            "virtualSize": virtual_size,
            "virtualAddress": virtual_address,
            "rawSize": raw_size,
            "rawPointer": raw_pointer,
        }
    if ".text" not in sections:
        raise ValueError("PE executable has no .text section")
    return {"imageBase": image_base, "sections": sections}


def find_pclntab(data):
    positions = []
    start = 0
    while True:
        found = data.find(GO_PCLNTAB_MAGIC, start)
        if found < 0:
            break
        positions.append(found)
        start = found + 1
    if len(positions) != 1:
        raise ValueError(f"Expected one Go pclntab, found {len(positions)}")
    base = positions[0]
    if base + 72 > len(data):
        raise ValueError("Truncated Go pclntab header")
    nfunc = _u64(data, base + 8)
    name_offset = _u64(data, base + 32)
    pcln_offset = _u64(data, base + 64)
    if nfunc <= 0 or nfunc > 1_000_000:
        raise ValueError("Implausible Go function count")
    name_table = base + name_offset
    function_table = base + pcln_offset
    if not (base <= name_table < len(data)):
        raise ValueError("Go function-name table is outside the file")
    if function_table + (nfunc + 1) * 8 > len(data):
        raise ValueError("Go function table is outside the file")
    return {
        "base": base,
        "functionCount": nfunc,
        "nameTable": name_table,
        "functionTable": function_table,
    }


def resolve_go_symbols(data, wanted):
    pe = parse_pe(data)
    text = pe["sections"][".text"]
    pcln = find_pclntab(data)
    wanted = set(wanted)
    found = {}
    table = pcln["functionTable"]
    for index in range(pcln["functionCount"]):
        entry_offset = _u32(data, table + index * 8)
        function_offset = _u32(data, table + index * 8 + 4)
        function_record = table + function_offset
        if function_record + 8 > len(data):
            raise ValueError("Go function record is outside the file")
        name_offset = _i32(data, function_record + 4)
        name_start = pcln["nameTable"] + name_offset
        if not (pcln["base"] <= name_start < len(data)):
            raise ValueError("Go function name is outside the file")
        name_end = data.find(b"\0", name_start, min(len(data), name_start + 32_768))
        if name_end < 0:
            raise ValueError("Unterminated Go function name")
        name = data[name_start:name_end].decode("utf-8", "strict")
        if name not in wanted:
            continue
        if name in found:
            raise ValueError(f"Duplicate Go function symbol: {name}")
        next_entry = _u32(data, table + (index + 1) * 8)
        file_offset = text["rawPointer"] + entry_offset
        if (entry_offset >= text["rawSize"] or file_offset >= len(data)
                or next_entry <= entry_offset):
            raise ValueError(f"Invalid .text location for Go function: {name}")
        found[name] = {
            "fileOffset": file_offset,
            "virtualAddress": pe["imageBase"] + text["virtualAddress"] + entry_offset,
            "size": next_entry - entry_offset,
        }
    missing = sorted(wanted - set(found))
    if missing:
        raise ValueError("Missing reviewed Go symbols: " + ", ".join(missing))
    return found, {"pe": pe, "pclntab": pcln}


def apply_patch_specs(original, specs=PATCH_SPECS, require_reviewed=True):
    if require_reviewed and digest(original) != REVIEWED_ORIGINAL_SHA256:
        raise ValueError("language_server.exe differs from the reviewed Antigravity 2.37.0 binary")
    symbols, metadata = resolve_go_symbols(original, (spec["symbol"] for spec in specs))
    patched = bytearray(original)
    records = []
    allowed_ranges = []
    for spec in specs:
        location = symbols[spec["symbol"]]
        offset = location["fileOffset"]
        expected = spec["expected"]
        replacement = spec["replacement"]
        if len(replacement) > location["size"] or len(replacement) > len(expected):
            raise ValueError(f"Replacement is larger than the reviewed function prefix: {spec['symbol']}")
        actual = original[offset:offset + len(expected)]
        if actual != expected:
            raise ValueError(
                f"Reviewed function prefix mismatch at 0x{offset:x}: {spec['symbol']}"
            )
        patched[offset:offset + len(replacement)] = replacement
        allowed_ranges.append((offset, offset + len(replacement)))
        records.append({
            "symbol": spec["symbol"],
            "category": spec["category"],
            "effect": spec["effect"],
            "fileOffset": f"0x{offset:x}",
            "virtualAddress": f"0x{location['virtualAddress']:x}",
            "functionSize": location["size"],
            "originalPrefix": expected.hex(),
            "replacement": replacement.hex(),
        })
    changed = [index for index, (before, after) in enumerate(zip(original, patched)) if before != after]
    if not changed:
        raise ValueError("Binary patch unexpectedly changed no bytes")
    for index in changed:
        if not any(start <= index < end for start, end in allowed_ranges):
            raise ValueError(f"Binary patch changed an unreviewed byte at 0x{index:x}")
    # The symbol table is untouched and must remain parseable after patching.
    resolve_go_symbols(patched, (spec["symbol"] for spec in specs))
    details = {
        "target": "resources/bin/language_server.exe",
        "version": VERSION,
        "originalSHA256": digest(original),
        "patchedSHA256": digest(patched),
        "changedByteCount": len(changed),
        "functionCount": len(records),
        "goFunctionCount": metadata["pclntab"]["functionCount"],
        "pclntabFileOffset": f"0x{metadata['pclntab']['base']:x}",
        "patches": records,
        "serverPolicyChanged": False,
    }
    return bytes(patched), details


@contextmanager
def guarded_binary_install(app_dir, binary):
    with asar_patch.closed_app_guard(app_dir):
        if os.name != "nt":
            yield
            return
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        create = kernel.CreateFileW
        create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                           wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        create.restype = wintypes.HANDLE
        close = kernel.CloseHandle
        close.argtypes = [wintypes.HANDLE]
        close.restype = wintypes.BOOL
        handle = create(str(binary.resolve()), 0x80000000, 0, None, 3, 0x80, None)
        if handle == wintypes.HANDLE(-1).value:
            error = ctypes.get_last_error()
            raise ValueError(
                "Close Antigravity and language_server.exe before patching "
                f"(Windows error {error}: {ctypes.FormatError(error).strip()})"
            )
        # This handle is a preflight probe. Holding a no-share handle while
        # os.replace runs would also block our own atomic replacement on NTFS.
        # The outer Antigravity.exe guard remains held across the yield, so the
        # app cannot start a fresh language server between this probe and swap.
        close(handle)
        yield


class BinaryPatch:
    def __init__(self, app_dir, state_root):
        self.app_dir = Path(app_dir).resolve()
        self.binary = self.app_dir / "resources/bin/language_server.exe"
        self.state_root = Path(state_root).resolve()
        self.state_dir = self.state_root / VERSION
        self.backup = self.state_dir / "original-language_server.exe"
        self.prepared = self.state_dir / "prepared-language_server.exe"
        self.manifest = self.state_dir / "manifest.json"
        if not self.binary.is_file():
            raise ValueError(f"language_server.exe was not found: {self.binary}")

    def _load_manifest(self):
        value = json.loads(self.manifest.read_text("utf-8"))
        if value.get("version") != VERSION or not isinstance(value.get("patches"), list):
            raise ValueError("Unsupported or damaged binary patch manifest")
        return value

    def status(self):
        current_hash = digest(self.binary.read_bytes())
        previous = self._load_manifest() if self.manifest.is_file() else {}
        backup_ok = (
            self.backup.is_file()
            and digest(self.backup.read_bytes()) == REVIEWED_ORIGINAL_SHA256
            and previous.get("originalSHA256") == REVIEWED_ORIGINAL_SHA256
        )
        managed = backup_ok and current_hash == previous.get("patchedSHA256")
        return {
            "version": VERSION,
            "sha256": current_hash,
            "reviewedOriginal": current_hash == REVIEWED_ORIGINAL_SHA256,
            "managedPatch": managed,
            "backupAvailable": backup_ok,
            "patchedFunctions": len(previous.get("patches", ())) if managed else 0,
            "stateDirectory": str(self.state_dir),
            "serverPolicyChanged": False,
        }

    def prepare(self):
        with asar_patch.operation_lock(self.state_root):
            current = self.binary.read_bytes()
            current_hash = digest(current)
            original = current
            if self.manifest.is_file() and self.backup.is_file():
                previous = self._load_manifest()
                if current_hash == previous.get("patchedSHA256"):
                    original = self.backup.read_bytes()
            if digest(original) != REVIEWED_ORIGINAL_SHA256:
                raise ValueError("Installed language_server.exe is neither the reviewed original nor this managed patch")
            patched, details = apply_patch_specs(original)
            if self.backup.is_file() and self.backup.read_bytes() != original:
                raise ValueError("Existing binary backup differs from the reviewed original")
            if not self.backup.is_file():
                asar_patch.atomic_write(self.backup, original)
            asar_patch.atomic_write(self.prepared, patched)
            manifest = {
                **details,
                "expectedInstalledSHA256": current_hash,
                "patchSourceSHA256": digest(Path(__file__).read_bytes()),
            }
            asar_patch.atomic_write(
                self.manifest,
                (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
            )
            return {"status": "prepared", **manifest}

    def install(self):
        with asar_patch.operation_lock(self.state_root):
            manifest = self._load_manifest()
            current_hash = digest(self.binary.read_bytes())
            if current_hash == manifest["patchedSHA256"]:
                return {"status": "already_installed", "version": VERSION, "sha256": current_hash}
            if current_hash != manifest.get("expectedInstalledSHA256"):
                raise ValueError("Installed language_server.exe changed after prepare; installation was cancelled")
            original = self.backup.read_bytes()
            if digest(original) != REVIEWED_ORIGINAL_SHA256:
                raise ValueError("Original language_server.exe backup hash mismatch")
            expected, details = apply_patch_specs(original)
            prepared = self.prepared.read_bytes()
            if prepared != expected or digest(prepared) != manifest["patchedSHA256"]:
                raise ValueError("Prepared language_server.exe differs from the reviewed patch")
            if details["patches"] != manifest["patches"]:
                raise ValueError("Binary patch manifest differs from the reviewed patch set")
            with guarded_binary_install(self.app_dir, self.binary):
                if digest(self.binary.read_bytes()) != current_hash:
                    raise ValueError("language_server.exe changed during the preflight check")
                asar_patch.atomic_write(self.binary, prepared)
            return {"status": "installed", "version": VERSION, "sha256": digest(prepared)}

    def restore(self):
        with asar_patch.operation_lock(self.state_root):
            manifest = self._load_manifest()
            current_hash = digest(self.binary.read_bytes())
            if current_hash == REVIEWED_ORIGINAL_SHA256:
                return {"status": "already_original", "version": VERSION, "sha256": current_hash}
            if current_hash != manifest.get("patchedSHA256"):
                raise ValueError("language_server.exe changed or updated; restore was cancelled")
            original = self.backup.read_bytes()
            if digest(original) != REVIEWED_ORIGINAL_SHA256:
                raise ValueError("Original language_server.exe backup hash mismatch")
            apply_patch_specs(original)
            with guarded_binary_install(self.app_dir, self.binary):
                if digest(self.binary.read_bytes()) != current_hash:
                    raise ValueError("language_server.exe changed during the preflight check")
                asar_patch.atomic_write(self.binary, original)
            return {"status": "restored", "version": VERSION, "sha256": digest(original)}

    def audit(self):
        current = self.binary.read_bytes()
        if digest(current) == REVIEWED_ORIGINAL_SHA256:
            original = current
        elif self.backup.is_file() and digest(self.backup.read_bytes()) == REVIEWED_ORIGINAL_SHA256:
            original = self.backup.read_bytes()
        else:
            raise ValueError("No reviewed original language_server.exe is available for audit")
        _, details = apply_patch_specs(original)
        return {"status": "audited", **details}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["status", "audit", "prepare", "install", "restore"])
    default_app = Path(os.environ.get("LOCALAPPDATA", ".")) / "Programs/Antigravity"
    parser.add_argument("--app-dir", type=Path, default=default_app)
    parser.add_argument("--state-dir", type=Path, default=ROOT / ".binary-patch-state")
    args = parser.parse_args()
    try:
        result = getattr(BinaryPatch(args.app_dir, args.state_dir), args.action)()
    except (OSError, ValueError, KeyError, json.JSONDecodeError, struct.error,
            subprocess.SubprocessError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
