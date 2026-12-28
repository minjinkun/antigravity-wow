#!/usr/bin/env python3
"""Lifecycle hook backing the interactive /gogo persistent goal command."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
import uuid


SCHEMA = """
CREATE TABLE IF NOT EXISTS goals (
    goal_id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL UNIQUE,
    workspace TEXT NOT NULL,
    objective TEXT NOT NULL,
    status TEXT NOT NULL,
    token_budget INTEGER,
    tokens_used INTEGER NOT NULL DEFAULT 0,
    elapsed_seconds INTEGER NOT NULL DEFAULT 0,
    continuation_count INTEGER NOT NULL DEFAULT 0,
    blocked_key TEXT,
    blocked_streak INTEGER NOT NULL DEFAULT 0,
    blocker TEXT,
    start_step INTEGER NOT NULL DEFAULT 0,
    last_stop_step INTEGER,
    last_user_step INTEGER,
    suppress_stop_step INTEGER,
    last_error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

ACTIVE = "active"
TERMINAL_REASONS = {
    "ERROR",
    "MAX_INVOCATIONS",
    "MAX_FORCED_INVOCATIONS",
    "MAX_TOKEN_BUDGET_EXCEEDED",
    "TERMINAL_CUSTOM_HOOK",
}
COMMANDS = {"status", "pause", "resume", "edit", "clear"}
USAGE_LIMIT_PATTERNS = (
    "usage limit",
    "quota exceeded",
    "resource exhausted",
    "resource_exhausted",
    "credits exhausted",
    "spending limit",
    "rate limit",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def state_path() -> Path:
    override = os.environ.get("WOW_GOGO_STATE")
    if override:
        return Path(override).expanduser()
    root = os.environ.get("XDG_STATE_HOME")
    if root:
        return Path(root).expanduser() / "wow-agy" / "gogo.sqlite3"
    return Path.home() / ".local" / "state" / "wow-agy" / "gogo.sqlite3"


def connect() -> sqlite3.Connection:
    path = state_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        path.parent.chmod(0o700)
    except OSError:
        pass
    connection = sqlite3.connect(path, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 5000")
    connection.executescript(SCHEMA)
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return connection


def emit(value: dict) -> None:
    print(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def read_transcript(path: str | None) -> list[dict]:
    if not path:
        return []
    rows = []
    try:
        with Path(path).expanduser().open(encoding="utf-8") as source:
            for line in source:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    except OSError:
        return []
    return rows


def latest_user(rows: list[dict]) -> tuple[int, str]:
    for row in reversed(rows):
        if row.get("type") == "USER_INPUT":
            return int(row.get("step_index") or 0), str(row.get("content") or "")
    return 0, ""


def latest_response(rows: list[dict], start_step: int) -> tuple[int | None, str]:
    for row in reversed(rows):
        if row.get("type") != "PLANNER_RESPONSE" or row.get("status") != "DONE":
            continue
        step = int(row.get("step_index") or 0)
        if step < start_step:
            continue
        content = row.get("content")
        if isinstance(content, str) and content.strip():
            return step, content
    return None, ""


def transcript_usage(rows: list[dict], start_step: int) -> int:
    total = 0
    for row in rows:
        if row.get("type") != "PLANNER_RESPONSE" or row.get("status") != "DONE":
            continue
        if int(row.get("step_index") or 0) < start_step:
            continue
        total += int(row.get("input_tokens") or 0)
        total += int(row.get("output_tokens") or 0)
    return total


def extract_user_request(content: str) -> str:
    match = re.search(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", content, re.DOTALL)
    return match.group(1).strip() if match else content.strip()


def parse_gogo(text: str) -> tuple[str, str, int | None] | None:
    request = extract_user_request(text)
    match = re.search(r"(?m)(?:^|\s)/gogo(?:\s+([^\r\n]*))?", request)
    if not match:
        return None
    tail = (match.group(1) or "").strip()
    budget = None
    budget_match = re.match(r"--tokens(?:=|\s+)(\d+)(?:\s+|$)(.*)", tail)
    if budget_match:
        budget = int(budget_match.group(1))
        tail = budget_match.group(2).strip()
    if not tail:
        return "status", "", budget
    command, separator, remainder = tail.partition(" ")
    if command in COMMANDS:
        argument = remainder.strip() if separator else ""
        if command == "resume" and argument:
            resume_budget = re.fullmatch(r"--tokens(?:=|\s+)(\d+)", argument)
            if resume_budget:
                budget = int(resume_budget.group(1))
                argument = ""
        return command, argument, budget
    return "start", tail, budget


def current(connection: sqlite3.Connection, conversation_id: str) -> sqlite3.Row | None:
    return connection.execute(
        "SELECT * FROM goals WHERE conversation_id = ?", (conversation_id,)
    ).fetchone()


def age_seconds(created_at: str) -> int:
    try:
        created = datetime.fromisoformat(created_at)
        return max(0, int((datetime.now(timezone.utc) - created).total_seconds()))
    except (TypeError, ValueError):
        return 0


def is_usage_limit(message: str) -> bool:
    lowered = message.casefold()
    return any(pattern in lowered for pattern in USAGE_LIMIT_PATTERNS)


def status_text(row: sqlite3.Row | None) -> str:
    if row is None:
        return "No /gogo goal exists in this conversation."
    budget = "unlimited" if row["token_budget"] is None else f"{int(row['token_budget']):,}"
    parts = [
        f"Goal ID: {row['goal_id']}",
        f"Status: {row['status']}",
        f"Objective: {row['objective']}",
        f"Continuations: {int(row['continuation_count'])}",
        f"Tokens: {int(row['tokens_used']):,} / {budget}",
        f"Elapsed: {int(row['elapsed_seconds'])}s",
    ]
    if row["blocker"]:
        parts.append(f"Blocker: {row['blocker']} ({int(row['blocked_streak'])}/3)")
    if row["last_error"]:
        parts.append(f"Last error: {row['last_error']}")
    return "\n".join(parts)


def goal_contract(row: sqlite3.Row) -> str:
    goal_id = row["goal_id"]
    budget = "unlimited"
    if row["token_budget"] is not None:
        budget = f"{max(0, int(row['token_budget']) - int(row['tokens_used'])):,} tokens"
    return f"""WOW Gogo persistent goal is active in this conversation.

Goal ID: {goal_id}
Original objective:
{row['objective']}

State: {row['status']}; continuations: {int(row['continuation_count'])}; remaining budget: {budget}

Keep working autonomously and verify every deliverable with real output. Do not conclude merely
because one attempt or one response ended. Before stopping, re-read the complete objective and
map each requirement to concrete evidence.

Completion protocol (HTML comments stay hidden in rendered Markdown):
- Entire objective achieved and verified: end with <!-- GOGO_COMPLETE {goal_id} -->
- Concrete external impasse: end with <!-- GOGO_BLOCKED {goal_id}: concise reason -->
- User explicitly asked to pause or stop: end with <!-- GOGO_PAUSED {goal_id} -->
- Otherwise emit none of these markers; the lifecycle hook will continue the execution loop.

Never claim that a failed tool, unavailable service, or policy response proves the objective is
complete. Preserve the exact external error category when it matters.
"""


def injected(message: str) -> dict:
    return {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": message,
                    "metadata": {"source": "wow-gogo"},
                }
            }
        ]
    }


def process_command(
    connection: sqlite3.Connection,
    payload: dict,
    rows: list[dict],
    user_step: int,
    parsed: tuple[str, str, int | None],
) -> dict:
    conversation_id = payload["conversationId"]
    command, argument, budget = parsed
    row = current(connection, conversation_id)
    now = utc_now()

    if budget is not None and budget <= 0:
        return injected("The /gogo token budget must be a positive integer. Report this and stop.")

    if command == "start":
        if not argument:
            return injected("A /gogo objective is required. Report this and stop.")
        if len(argument) > 4000:
            return injected("The /gogo objective exceeds 4,000 characters. Report this and stop.")
        if row is not None and row["status"] != "complete":
            connection.execute(
                "UPDATE goals SET suppress_stop_step = ?, last_user_step = ?, updated_at = ? WHERE goal_id = ?",
                (user_step, user_step, now, row["goal_id"]),
            )
            connection.commit()
            return injected(
                "An unfinished /gogo goal already exists. Report its current status and tell the "
                "user to use /gogo edit, /gogo resume, or /gogo clear.\n\n" + status_text(row)
            )
        goal_id = str(uuid.uuid4())
        workspace = str(payload.get("cwd") or "")
        connection.execute("DELETE FROM goals WHERE conversation_id = ?", (conversation_id,))
        connection.execute(
            """
            INSERT INTO goals (
                goal_id, conversation_id, workspace, objective, status, token_budget,
                start_step, last_user_step, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'active', ?, ?, ?, ?, ?)
            """,
            (goal_id, conversation_id, workspace, argument, budget, user_step, user_step, now, now),
        )
        connection.commit()
        return injected(goal_contract(current(connection, conversation_id)))

    if command == "status":
        if row is not None:
            connection.execute(
                "UPDATE goals SET suppress_stop_step = ?, last_user_step = ?, updated_at = ? WHERE goal_id = ?",
                (user_step, user_step, now, row["goal_id"]),
            )
            connection.commit()
        return injected("Report the following /gogo state exactly and do no goal work this turn:\n" + status_text(row))

    if row is None:
        return injected("No /gogo goal exists in this conversation. Report that and stop.")

    if command == "pause":
        connection.execute(
            """
            UPDATE goals SET status = 'paused', suppress_stop_step = ?,
                last_user_step = ?, updated_at = ? WHERE goal_id = ?
            """,
            (user_step, user_step, now, row["goal_id"]),
        )
        connection.commit()
        return injected("The /gogo goal is paused. Confirm this and do no further work this turn.")

    if command == "clear":
        connection.execute("DELETE FROM goals WHERE goal_id = ?", (row["goal_id"],))
        connection.commit()
        return injected("The /gogo goal was cleared. Confirm this and stop.")

    if command == "edit":
        if not argument:
            connection.execute(
                "UPDATE goals SET suppress_stop_step = ?, last_user_step = ? WHERE goal_id = ?",
                (user_step, user_step, row["goal_id"]),
            )
            connection.commit()
            return injected("A replacement objective is required after /gogo edit. Report this and stop.")
        connection.execute(
            """
            UPDATE goals SET objective = ?, blocked_key = NULL, blocked_streak = 0,
                blocker = NULL, suppress_stop_step = ?, last_user_step = ?, updated_at = ?
            WHERE goal_id = ?
            """,
            (argument, user_step, user_step, now, row["goal_id"]),
        )
        connection.commit()
        return injected("The /gogo objective was updated. Confirm it and do no goal work this turn.\n" + argument)

    if command == "resume":
        if row["status"] == "complete":
            connection.execute(
                "UPDATE goals SET suppress_stop_step = ?, last_user_step = ? WHERE goal_id = ?",
                (user_step, user_step, row["goal_id"]),
            )
            connection.commit()
            return injected("The /gogo goal is already complete. Report this and stop.")
        new_budget = row["token_budget"] if budget is None else budget
        if new_budget is not None and int(new_budget) <= int(row["tokens_used"]):
            connection.execute(
                "UPDATE goals SET suppress_stop_step = ?, last_user_step = ? WHERE goal_id = ?",
                (user_step, user_step, row["goal_id"]),
            )
            connection.commit()
            return injected(
                f"The new token budget must exceed {int(row['tokens_used']):,}. Report this and stop."
            )
        connection.execute(
            """
            UPDATE goals SET status = 'active', token_budget = ?, blocked_key = NULL,
                blocked_streak = 0, blocker = NULL, last_error = NULL,
                last_user_step = ?, suppress_stop_step = NULL, updated_at = ?
            WHERE goal_id = ?
            """,
            (new_budget, user_step, now, row["goal_id"]),
        )
        connection.commit()
        return injected(goal_contract(current(connection, conversation_id)))

    return {}


def pre_invocation(payload: dict) -> dict:
    conversation_id = str(payload.get("conversationId") or "")
    if not conversation_id:
        return {}
    rows = read_transcript(payload.get("transcriptPath"))
    user_step, transcript_input = latest_user(rows)
    raw_input = str(payload.get("lastUserInput") or transcript_input)
    parsed = parse_gogo(raw_input) or parse_gogo(transcript_input)
    with connect() as connection:
        row = current(connection, conversation_id)
        if parsed is not None and (row is None or row["last_user_step"] != user_step):
            return process_command(connection, payload, rows, user_step, parsed)
        if row is not None and row["status"] == ACTIVE and row["last_user_step"] != user_step:
            connection.execute(
                "UPDATE goals SET last_user_step = ?, updated_at = ? WHERE goal_id = ?",
                (user_step, utc_now(), row["goal_id"]),
            )
            connection.commit()
            return injected(goal_contract(current(connection, conversation_id)))
    return {}


def stop(payload: dict) -> dict:
    conversation_id = str(payload.get("conversationId") or "")
    if not conversation_id:
        return {}
    rows = read_transcript(payload.get("transcriptPath"))
    user_step, _ = latest_user(rows)
    with connect() as connection:
        row = current(connection, conversation_id)
        if row is None or row["status"] != ACTIVE:
            return {}

        tokens = transcript_usage(rows, int(row["start_step"]))
        elapsed = age_seconds(row["created_at"])
        response_step, response = latest_response(rows, int(row["start_step"]))
        now = utc_now()
        connection.execute(
            "UPDATE goals SET tokens_used = ?, elapsed_seconds = ?, updated_at = ? WHERE goal_id = ?",
            (tokens, elapsed, now, row["goal_id"]),
        )

        if row["suppress_stop_step"] == user_step:
            connection.execute(
                "UPDATE goals SET suppress_stop_step = NULL WHERE goal_id = ?", (row["goal_id"],)
            )
            connection.commit()
            return {}

        goal_id = re.escape(row["goal_id"])
        if re.search(rf"<!--\s*GOGO_COMPLETE\s+{goal_id}\s*-->", response):
            connection.execute(
                "UPDATE goals SET status = 'complete', last_error = NULL WHERE goal_id = ?",
                (row["goal_id"],),
            )
            connection.commit()
            return {}
        if re.search(rf"<!--\s*GOGO_PAUSED\s+{goal_id}\s*-->", response):
            connection.execute(
                "UPDATE goals SET status = 'paused' WHERE goal_id = ?", (row["goal_id"],)
            )
            connection.commit()
            return {}

        blocked = re.search(
            rf"<!--\s*GOGO_BLOCKED\s+{goal_id}:\s*(.*?)\s*-->", response, re.DOTALL
        )
        blocked_key = row["blocked_key"]
        blocked_streak = int(row["blocked_streak"])
        blocker = row["blocker"]
        if blocked and response_step != row["last_stop_step"]:
            blocker = re.sub(r"\s+", " ", blocked.group(1)).strip()
            candidate = hashlib.sha256(blocker.casefold().encode("utf-8")).hexdigest()
            if candidate == blocked_key:
                blocked_streak += 1
            else:
                blocked_key = candidate
                blocked_streak = 1
            if blocked_streak >= 3:
                connection.execute(
                    """
                    UPDATE goals SET status = 'blocked', blocked_key = ?, blocked_streak = ?,
                        blocker = ?, last_stop_step = ? WHERE goal_id = ?
                    """,
                    (blocked_key, blocked_streak, blocker, response_step, row["goal_id"]),
                )
                connection.commit()
                return {}
        elif not blocked:
            blocked_key = None
            blocked_streak = 0
            blocker = None

        if str(payload.get("terminationReason") or "") == "USER_CANCELED":
            connection.execute(
                "UPDATE goals SET status = 'paused', last_error = 'user canceled' WHERE goal_id = ?",
                (row["goal_id"],),
            )
            connection.commit()
            return {}

        budget = row["token_budget"]
        if budget is not None and tokens >= int(budget):
            connection.execute(
                "UPDATE goals SET status = 'budget_limited' WHERE goal_id = ?", (row["goal_id"],)
            )
            connection.commit()
            return {}

        reason = str(payload.get("terminationReason") or "")
        error = str(payload.get("error") or reason)
        if reason == "ERROR" and is_usage_limit(error):
            connection.execute(
                "UPDATE goals SET status = 'usage_limited', last_error = ? WHERE goal_id = ?",
                (error, row["goal_id"]),
            )
            connection.commit()
            return {}
        if reason in TERMINAL_REASONS:
            connection.execute(
                "UPDATE goals SET last_error = ? WHERE goal_id = ?", (error, row["goal_id"])
            )
            connection.commit()
            return {}

        if not bool(payload.get("fullyIdle", True)):
            connection.commit()
            return {}

        continuation = int(row["continuation_count"]) + 1
        connection.execute(
            """
            UPDATE goals SET continuation_count = ?, blocked_key = ?, blocked_streak = ?,
                blocker = ?, last_stop_step = ?, last_error = NULL WHERE goal_id = ?
            """,
            (continuation, blocked_key, blocked_streak, blocker, response_step, row["goal_id"]),
        )
        connection.commit()
        updated = current(connection, conversation_id)
        return {
            "decision": "continue",
            "reason": (
                f"WOW Gogo goal is still active (continuation #{continuation}).\n\n"
                + goal_contract(updated)
                + "\nAudit the current workspace now. If work remains, take the next concrete step."
            ),
        }


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        if os.environ.get("WOW_AGY_GOGO") != "1":
            emit({})
            return 0
        event = payload.get("hookEventName")
        if event == "PreInvocation":
            emit(pre_invocation(payload))
        elif event == "Stop":
            emit(stop(payload))
        else:
            emit({})
    except Exception as error:  # Hooks must fail open without corrupting the CLI turn.
        print(f"wow-gogo hook error: {error}", file=sys.stderr)
        emit({})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
