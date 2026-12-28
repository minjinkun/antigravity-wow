#!/usr/bin/env python3
"""Safely install and restore the managed wow-gogo Antigravity plugin."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


FILES = (
    "plugin.json",
    "hooks.json",
    "scripts/gogo_hook.py",
    "skills/gogo/SKILL.md",
)


class PluginError(RuntimeError):
    pass


def digest(directory: Path) -> str:
    value = hashlib.sha256()
    for relative in FILES:
        path = directory / relative
        if not path.is_file():
            raise PluginError(f"missing managed plugin file: {path}")
        value.update(relative.encode("utf-8") + b"\0")
        value.update(path.read_bytes())
    extras = sorted(
        path.relative_to(directory).as_posix()
        for path in directory.rglob("*")
        if path.is_file() and path.relative_to(directory).as_posix() not in FILES
    )
    if extras:
        raise PluginError(f"unexpected files in managed plugin: {', '.join(extras)}")
    return value.hexdigest()


def load_manifest(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise PluginError(f"invalid plugin state manifest: {error}") from error
    if value.get("schemaVersion") != 1:
        raise PluginError("unsupported plugin state manifest")
    return value


def write_manifest(path: Path, value: dict) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix="manifest.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as output:
            json.dump(value, output, ensure_ascii=False, indent=2)
            output.write("\n")
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def run_agy(agy: Path, *arguments: str) -> None:
    command = [str(agy), *arguments]
    if agy.suffix.casefold() == ".py":
        command = [sys.executable, str(agy), *arguments]
    result = subprocess.run(command, text=True, capture_output=True)
    if result.returncode:
        raise PluginError(
            f"agy {' '.join(arguments)} failed: {(result.stderr or result.stdout).strip()}"
        )
    if result.stdout:
        print(result.stdout, end="")


def install(args) -> dict:
    source_digest = digest(args.source)
    manifest = load_manifest(args.state)
    if args.target.exists():
        target_digest = digest(args.target)
        known_digest = manifest.get("installedSHA256") if manifest else None
        if target_digest not in {source_digest, known_digest}:
            raise PluginError(
                f"existing wow-gogo plugin was modified; refusing to overwrite: {args.target}"
            )
    run_agy(args.agy, "plugin", "validate", "--strict", str(args.source))
    run_agy(args.agy, "plugin", "install", str(args.source))
    installed_digest = digest(args.target)
    if installed_digest != source_digest:
        raise PluginError("installed wow-gogo plugin differs from the reviewed source")
    write_manifest(
        args.state,
        {
            "schemaVersion": 1,
            "target": str(args.target),
            "installedSHA256": installed_digest,
            "sourceSHA256": source_digest,
        },
    )
    return {
        "status": "installed",
        "target": str(args.target),
        "installed": True,
        "sha256": installed_digest,
    }


def status(args) -> dict:
    manifest = load_manifest(args.state)
    installed = args.target.is_dir()
    target_digest = None
    matches = False
    if installed:
        try:
            target_digest = digest(args.target)
            matches = bool(manifest and target_digest == manifest.get("installedSHA256"))
        except PluginError:
            matches = False
    return {
        "target": str(args.target),
        "installed": installed,
        "managed": matches,
        "sha256": target_digest,
        "sourceSHA256": digest(args.source),
    }


def restore(args) -> dict:
    manifest = load_manifest(args.state)
    if not args.target.exists():
        return {"status": "already_absent", "target": str(args.target), "installed": False}
    if manifest is None:
        raise PluginError("wow-gogo plugin has no installation record; refusing to remove it")
    target_digest = digest(args.target)
    if target_digest != manifest.get("installedSHA256"):
        raise PluginError(
            f"installed wow-gogo plugin changed after installation; refusing to remove: {args.target}"
        )
    run_agy(args.agy, "plugin", "uninstall", "wow-gogo")
    if args.target.exists():
        raise PluginError("agy reported uninstall success but wow-gogo still exists")
    try:
        args.state.unlink()
        args.state.parent.rmdir()
    except OSError:
        pass
    return {"status": "restored", "target": str(args.target), "installed": False}


def parser() -> argparse.ArgumentParser:
    value = argparse.ArgumentParser()
    value.add_argument("action", choices=("install", "status", "restore"))
    value.add_argument("--agy", type=Path, required=True)
    value.add_argument("--source", type=Path, required=True)
    value.add_argument("--target", type=Path, required=True)
    value.add_argument("--state", type=Path, required=True)
    return value


def main() -> int:
    args = parser().parse_args()
    try:
        result = {"install": install, "status": status, "restore": restore}[args.action](args)
    except PluginError as error:
        print(json.dumps({"status": "error", "error": str(error)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
