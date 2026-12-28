#!/usr/bin/env python3
"""Windows launcher for the reviewed private wow-agy runtime."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

VERSION = "1.6.4"
REVIEWED_ORIGINAL_SHA256 = "a96005a611213c9136a0d54c3b842076c2ee93ee7fd40455e24bd84da1203018"
ADMINISTRATIVE = {
    "acp",
    "agent",
    "agents",
    "agentview",
    "changelog",
    "conversations",
    "help",
    "install",
    "login",
    "logout",
    "mcp",
    "mic-serve",
    "models",
    "plugin",
    "plugins",
    "remote-control",
    "server",
    "update",
    "usage",
}


def default_runtime(environment: dict[str, str]) -> Path:
    override = environment.get("WOW_AGY_RUNTIME")
    if override:
        return Path(override)
    local = environment.get("LOCALAPPDATA")
    root = Path(local) if local else Path.home() / "AppData" / "Local"
    name = f"wow-agy-{VERSION}-{REVIEWED_ORIGINAL_SHA256[:12]}"
    return root / "agy" / "wow" / name / "agy.exe"


def enabled(environment: dict[str, str], name: str, default: bool = True) -> bool:
    value = environment.get(name)
    if value is None:
        return default
    return value != "0"


def launcher_command(arguments: list[str], environment: dict[str, str]) -> tuple[list[str], dict[str, str]]:
    runtime = default_runtime(environment)
    child_environment = dict(environment)
    child_environment["AGY_CLI_DISABLE_AUTO_UPDATE"] = "1"
    child_environment["WOW_AGY_GOGO"] = "1"
    if enabled(environment, "WOW_AGY_RELAX_CONTENT"):
        child_environment["AGY_CLI_DISABLE_SAFETY_FILTERING"] = "1"
    else:
        child_environment.pop("AGY_CLI_DISABLE_SAFETY_FILTERING", None)

    administrative = bool(arguments and arguments[0] in ADMINISTRATIVE)
    if any(argument in {"-h", "--help", "-v", "--version"} for argument in arguments):
        administrative = True

    prefix: list[str] = []
    if not administrative:
        explicit_model = any(
            argument == "--model" or argument.startswith("--model=") for argument in arguments
        )
        explicit_agent = any(
            argument == "--agent" or argument.startswith("--agent=") for argument in arguments
        )
        explicit_permissions = any(
            argument in {"--dangerously-skip-permissions", "--sandbox", "--mode"}
            or argument.startswith("--sandbox=")
            or argument.startswith("--mode=")
            for argument in arguments
        )

        model = environment.get("WOW_AGY_MODEL", "gemini-4-neon-high")
        if not explicit_model and model and model != "off":
            prefix.extend(["--model", model])
        agent = environment.get("WOW_AGY_AGENT", "off")
        if not explicit_agent and agent and agent != "off":
            prefix.extend(["--agent", agent])
        if not explicit_permissions:
            if enabled(environment, "WOW_AGY_YOLO"):
                prefix.append("--dangerously-skip-permissions")
            else:
                mode = environment.get("WOW_AGY_MODE", "auto")
                if mode and mode != "off":
                    prefix.extend(["--mode", mode])

    return [str(runtime), *prefix, *arguments], child_environment


def main() -> int:
    command, environment = launcher_command(sys.argv[1:], dict(os.environ))
    runtime = Path(command[0])
    if not runtime.is_file():
        print(f"wow-agy: 검증된 Windows 전용 런타임이 없습니다: {runtime}", file=sys.stderr)
        print("install-wow-agy-windows.ps1을 먼저 실행하세요.", file=sys.stderr)
        return 1
    try:
        return subprocess.run(command, env=environment).returncode
    except OSError as error:
        print(f"wow-agy: Windows 런타임 실행 실패: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
