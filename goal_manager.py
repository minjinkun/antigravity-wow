#!/usr/bin/env python3
"""Persistent Codex-style goals for the reviewed wow-agy runtime.

The Antigravity binary already has a native /goal stop hook.  This controller
uses the documented headless stream protocol instead so it can add durable
status, budgets, pause/resume/edit/clear, and explicit automatic turns without
patching Google's goal implementation.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import sqlite3
import subprocess
import sys
import time
import uuid


GOAL_STATUSES = (
    "active",
    "paused",
    "blocked",
    "usage_limited",
    "budget_limited",
    "complete",
)
RESUMABLE_STATUSES = {"paused", "blocked", "usage_limited", "budget_limited"}
USAGE_LIMIT_PATTERNS = (
    "usage limit",
    "quota exceeded",
    "quota limit",
    "resource exhausted",
    "resource_exhausted",
    "credits exhausted",
    "spending limit",
    "rate limit",
    "rate_limit",
)
MAX_OBJECTIVE_LENGTH = 4000

RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": ["active", "complete", "blocked"]},
        "summary": {"type": "string"},
        "evidence": {"type": "array", "items": {"type": "string"}},
        "blocker": {"type": "string"},
    },
    "required": ["status", "summary", "evidence", "blocker"],
    "additionalProperties": False,
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS goals (
    goal_id TEXT PRIMARY KEY,
    workspace TEXT NOT NULL,
    objective TEXT NOT NULL,
    status TEXT NOT NULL,
    token_budget INTEGER,
    tokens_used INTEGER NOT NULL DEFAULT 0,
    time_used_seconds REAL NOT NULL DEFAULT 0,
    turns_used INTEGER NOT NULL DEFAULT 0,
    conversation_id TEXT,
    model TEXT,
    agent TEXT,
    yolo INTEGER NOT NULL DEFAULT 1,
    blocked_key TEXT,
    blocked_streak INTEGER NOT NULL DEFAULT 0,
    blocker TEXT,
    last_summary TEXT,
    last_evidence TEXT,
    last_error TEXT,
    runner_pid INTEGER,
    runner_start_ticks INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS current_goals (
    workspace TEXT PRIMARY KEY,
    goal_id TEXT NOT NULL REFERENCES goals(goal_id)
);
CREATE INDEX IF NOT EXISTS goals_workspace_created
    ON goals(workspace, created_at DESC);
"""


class GoalError(RuntimeError):
    pass


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def default_state_path() -> Path:
    override = os.environ.get("WOW_AGY_GOAL_STATE")
    if override:
        return Path(override).expanduser()
    state_root = os.environ.get("XDG_STATE_HOME")
    if state_root:
        return Path(state_root).expanduser() / "wow-agy" / "goals.sqlite3"
    return Path.home() / ".local" / "state" / "wow-agy" / "goals.sqlite3"


def process_start_ticks(pid: int) -> int | None:
    """Return Linux /proc start ticks, which disambiguate reused PIDs."""
    try:
        value = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        tail = value[value.rfind(")") + 2 :].split()
        return int(tail[19])
    except (OSError, ValueError, IndexError):
        return None


def runner_is_alive(row: sqlite3.Row) -> bool:
    pid = row["runner_pid"]
    expected = row["runner_start_ticks"]
    if pid is None or expected is None:
        return False
    return process_start_ticks(int(pid)) == int(expected)


class GoalStore:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            self.path.parent.chmod(0o700)
        except OSError:
            pass
        with self.connect() as connection:
            connection.executescript(SCHEMA)
        try:
            self.path.chmod(0o600)
        except OSError:
            pass

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    @contextmanager
    def transaction(self):
        connection = self.connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def _current(connection: sqlite3.Connection, workspace: str) -> sqlite3.Row | None:
        return connection.execute(
            """
            SELECT goals.* FROM current_goals
            JOIN goals ON goals.goal_id = current_goals.goal_id
            WHERE current_goals.workspace = ?
            """,
            (workspace,),
        ).fetchone()

    def current(self, workspace: str) -> sqlite3.Row | None:
        with self.connect() as connection:
            return self._current(connection, workspace)

    def by_id(self, goal_id: str) -> sqlite3.Row | None:
        with self.connect() as connection:
            return connection.execute(
                "SELECT * FROM goals WHERE goal_id = ?", (goal_id,)
            ).fetchone()

    def create(
        self,
        workspace: str,
        objective: str,
        token_budget: int | None,
        model: str | None,
        agent: str | None,
        yolo: bool,
    ) -> sqlite3.Row:
        objective = objective.strip()
        if not objective:
            raise GoalError("목표가 비어 있습니다.")
        if len(objective) > MAX_OBJECTIVE_LENGTH:
            raise GoalError(f"목표는 {MAX_OBJECTIVE_LENGTH:,}자 이하여야 합니다.")
        if token_budget is not None and token_budget <= 0:
            raise GoalError("토큰 예산은 양수여야 합니다.")
        goal_id = str(uuid.uuid4())
        now = utc_now()
        with self.transaction() as connection:
            current = self._current(connection, workspace)
            if current is not None and current["status"] != "complete":
                raise GoalError(
                    f"완료되지 않은 목표가 있습니다: {current['goal_id']} "
                    f"({current['status']}). 먼저 resume, clear 또는 pause를 사용하세요."
                )
            connection.execute(
                """
                INSERT INTO goals (
                    goal_id, workspace, objective, status, token_budget,
                    model, agent, yolo, created_at, updated_at
                ) VALUES (?, ?, ?, 'active', ?, ?, ?, ?, ?, ?)
                """,
                (
                    goal_id,
                    workspace,
                    objective,
                    token_budget,
                    model,
                    agent,
                    int(yolo),
                    now,
                    now,
                ),
            )
            connection.execute(
                """
                INSERT INTO current_goals(workspace, goal_id) VALUES (?, ?)
                ON CONFLICT(workspace) DO UPDATE SET goal_id = excluded.goal_id
                """,
                (workspace, goal_id),
            )
            return self._current(connection, workspace)

    def claim_runner(self, goal_id: str) -> sqlite3.Row:
        pid = os.getpid()
        ticks = process_start_ticks(pid)
        if ticks is None:
            raise GoalError("현재 goal runner의 프로세스 식별자를 확인할 수 없습니다.")
        with self.transaction() as connection:
            row = connection.execute(
                "SELECT * FROM goals WHERE goal_id = ?", (goal_id,)
            ).fetchone()
            if row is None:
                raise GoalError("목표를 찾을 수 없습니다.")
            if row["status"] != "active":
                raise GoalError(f"목표 상태가 active가 아닙니다: {row['status']}")
            if runner_is_alive(row):
                raise GoalError(f"목표가 이미 PID {row['runner_pid']}에서 실행 중입니다.")
            connection.execute(
                """
                UPDATE goals SET runner_pid = ?, runner_start_ticks = ?, updated_at = ?
                WHERE goal_id = ?
                """,
                (pid, ticks, utc_now(), goal_id),
            )
            return connection.execute(
                "SELECT * FROM goals WHERE goal_id = ?", (goal_id,)
            ).fetchone()

    def release_runner(self, goal_id: str) -> None:
        with self.transaction() as connection:
            connection.execute(
                """
                UPDATE goals SET runner_pid = NULL, runner_start_ticks = NULL,
                    updated_at = ?
                WHERE goal_id = ? AND runner_pid = ?
                """,
                (utc_now(), goal_id, os.getpid()),
            )

    def pause(self, workspace: str) -> tuple[sqlite3.Row, int | None]:
        with self.transaction() as connection:
            row = self._current(connection, workspace)
            if row is None:
                raise GoalError("현재 작업 디렉터리에 목표가 없습니다.")
            if row["status"] == "paused":
                return row, None
            if row["status"] != "active":
                raise GoalError(f"active 목표만 일시정지할 수 있습니다: {row['status']}")
            runner_pid = int(row["runner_pid"]) if runner_is_alive(row) else None
            connection.execute(
                "UPDATE goals SET status = 'paused', updated_at = ? WHERE goal_id = ?",
                (utc_now(), row["goal_id"]),
            )
            return self._current(connection, workspace), runner_pid

    def resume(self, workspace: str, token_budget: int | None) -> sqlite3.Row:
        with self.transaction() as connection:
            row = self._current(connection, workspace)
            if row is None:
                raise GoalError("현재 작업 디렉터리에 목표가 없습니다.")
            if row["status"] == "active":
                if runner_is_alive(row):
                    raise GoalError(f"목표가 이미 PID {row['runner_pid']}에서 실행 중입니다.")
            elif row["status"] not in RESUMABLE_STATUSES:
                raise GoalError(f"이 상태에서는 재개할 수 없습니다: {row['status']}")
            budget = row["token_budget"] if token_budget is None else token_budget
            if budget is not None and int(budget) <= int(row["tokens_used"]):
                raise GoalError(
                    f"새 토큰 예산은 현재 사용량 {row['tokens_used']:,}보다 커야 합니다."
                )
            connection.execute(
                """
                UPDATE goals SET status = 'active', token_budget = ?,
                    blocked_key = NULL, blocked_streak = 0, blocker = NULL,
                    last_error = NULL, updated_at = ?
                WHERE goal_id = ?
                """,
                (budget, utc_now(), row["goal_id"]),
            )
            return self._current(connection, workspace)

    def edit(self, workspace: str, objective: str) -> sqlite3.Row:
        objective = objective.strip()
        if not objective:
            raise GoalError("목표가 비어 있습니다.")
        if len(objective) > MAX_OBJECTIVE_LENGTH:
            raise GoalError(f"목표는 {MAX_OBJECTIVE_LENGTH:,}자 이하여야 합니다.")
        with self.transaction() as connection:
            row = self._current(connection, workspace)
            if row is None:
                raise GoalError("현재 작업 디렉터리에 목표가 없습니다.")
            if row["status"] == "complete":
                raise GoalError("완료된 목표는 편집할 수 없습니다. 새 목표를 만드세요.")
            if runner_is_alive(row):
                raise GoalError("실행 중인 목표는 편집할 수 없습니다. 먼저 pause를 실행하세요.")
            connection.execute(
                """
                UPDATE goals SET objective = ?, blocked_key = NULL,
                    blocked_streak = 0, blocker = NULL, updated_at = ?
                WHERE goal_id = ?
                """,
                (objective, utc_now(), row["goal_id"]),
            )
            return self._current(connection, workspace)

    def clear(self, workspace: str) -> sqlite3.Row:
        with self.transaction() as connection:
            row = self._current(connection, workspace)
            if row is None:
                raise GoalError("현재 작업 디렉터리에 목표가 없습니다.")
            if runner_is_alive(row):
                raise GoalError("실행 중인 목표는 지울 수 없습니다. 먼저 pause를 실행하세요.")
            connection.execute("DELETE FROM current_goals WHERE workspace = ?", (workspace,))
            return row

    def history(self, workspace: str) -> list[sqlite3.Row]:
        with self.connect() as connection:
            return connection.execute(
                "SELECT * FROM goals WHERE workspace = ? ORDER BY created_at DESC",
                (workspace,),
            ).fetchall()

    def record_turn(
        self,
        goal_id: str,
        *,
        conversation_id: str | None,
        tokens: int,
        elapsed: float,
        result: dict | None,
        error: str | None,
    ) -> sqlite3.Row:
        with self.transaction() as connection:
            row = connection.execute(
                "SELECT * FROM goals WHERE goal_id = ?", (goal_id,)
            ).fetchone()
            if row is None:
                raise GoalError("목표가 실행 중 삭제되었습니다.")

            new_tokens = int(row["tokens_used"]) + max(0, int(tokens))
            new_time = float(row["time_used_seconds"]) + max(0.0, elapsed)
            new_turns = int(row["turns_used"]) + 1
            status = row["status"]
            blocked_key = row["blocked_key"]
            blocked_streak = int(row["blocked_streak"])
            blocker = row["blocker"]
            summary = row["last_summary"]
            evidence_json = row["last_evidence"]
            last_error = error

            # A concurrent `pause` wins over any model-reported status.
            if status == "active" and result is not None:
                model_status = result.get("status")
                summary = str(result.get("summary", "")).strip()
                evidence = result.get("evidence", [])
                if not isinstance(evidence, list):
                    evidence = []
                evidence_json = json.dumps(
                    [str(item) for item in evidence], ensure_ascii=False
                )
                reported_blocker = str(result.get("blocker", "")).strip()
                if model_status == "complete":
                    status = "complete"
                    blocked_key = None
                    blocked_streak = 0
                    blocker = None
                elif model_status == "blocked" and reported_blocker:
                    normalized = re.sub(r"\s+", " ", reported_blocker.casefold()).strip()
                    candidate_key = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
                    if candidate_key == blocked_key:
                        blocked_streak += 1
                    else:
                        blocked_key = candidate_key
                        blocked_streak = 1
                    blocker = reported_blocker
                    if blocked_streak >= 3:
                        status = "blocked"
                else:
                    blocked_key = None
                    blocked_streak = 0
                    blocker = None

            if status == "active" and error and is_usage_limit(error):
                status = "usage_limited"
            budget = row["token_budget"]
            if (
                status == "active"
                and budget is not None
                and new_tokens >= int(budget)
            ):
                status = "budget_limited"

            connection.execute(
                """
                UPDATE goals SET status = ?, tokens_used = ?, time_used_seconds = ?,
                    turns_used = ?, conversation_id = COALESCE(?, conversation_id),
                    blocked_key = ?, blocked_streak = ?, blocker = ?,
                    last_summary = ?, last_evidence = ?, last_error = ?, updated_at = ?
                WHERE goal_id = ?
                """,
                (
                    status,
                    new_tokens,
                    new_time,
                    new_turns,
                    conversation_id,
                    blocked_key,
                    blocked_streak,
                    blocker,
                    summary,
                    evidence_json,
                    last_error,
                    utc_now(),
                    goal_id,
                ),
            )
            return connection.execute(
                "SELECT * FROM goals WHERE goal_id = ?", (goal_id,)
            ).fetchone()

    def set_paused_after_interrupt(self, goal_id: str) -> None:
        with self.transaction() as connection:
            connection.execute(
                """
                UPDATE goals SET status = 'paused', updated_at = ?
                WHERE goal_id = ? AND status = 'active'
                """,
                (utc_now(), goal_id),
            )


def is_usage_limit(message: str) -> bool:
    lowered = message.casefold()
    return any(pattern in lowered for pattern in USAGE_LIMIT_PATTERNS)


def format_duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}h {minutes}m {secs}s"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


def row_as_dict(row: sqlite3.Row) -> dict:
    value = dict(row)
    value["yolo"] = bool(value["yolo"])
    value["running"] = runner_is_alive(row)
    if value.get("last_evidence"):
        try:
            value["last_evidence"] = json.loads(value["last_evidence"])
        except json.JSONDecodeError:
            pass
    return value


def print_status(row: sqlite3.Row, *, json_output: bool = False) -> None:
    if json_output:
        print(json.dumps(row_as_dict(row), ensure_ascii=False, indent=2))
        return
    budget = "unlimited"
    if row["token_budget"] is not None:
        budget = f"{int(row['token_budget']):,}"
    running = f" (PID {row['runner_pid']} 실행 중)" if runner_is_alive(row) else ""
    print(f"Goal: {row['goal_id']}")
    print(f"Status: {row['status']}{running}")
    print(f"Objective: {row['objective']}")
    print(f"Turns: {int(row['turns_used']):,}")
    print(f"Tokens: {int(row['tokens_used']):,} / {budget}")
    print(f"Elapsed: {format_duration(float(row['time_used_seconds']))}")
    if row["conversation_id"]:
        print(f"Conversation: {row['conversation_id']}")
    if row["blocker"]:
        print(f"Blocker: {row['blocker']} ({int(row['blocked_streak'])}/3)")
    if row["last_error"]:
        print(f"Last error: {row['last_error']}")


def render_prompt(row: sqlite3.Row) -> str:
    remaining = "unlimited"
    if row["token_budget"] is not None:
        remaining = f"{max(0, int(row['token_budget']) - int(row['tokens_used'])):,} tokens"
    if int(row["turns_used"]) == 0:
        lead = "This is the first turn of a persistent goal."
    else:
        lead = (
            f"This is automatic continuation #{int(row['turns_used'])} of a persistent goal. "
            "No new user input is required."
        )
    return f"""{lead}

Goal ID: {row['goal_id']}
Original objective:
{row['objective']}

Controller state:
- completed turns: {int(row['turns_used'])}
- tokens used: {int(row['tokens_used'])}
- remaining token budget: {remaining}
- repeated blocker count: {int(row['blocked_streak'])}/3

Work autonomously on the objective. Inspect the real workspace, execute the next useful steps,
and verify results with actual files, tests, build output, or other concrete evidence. Re-read the
entire objective before concluding. Do not invoke Antigravity's built-in goal command; this
external controller owns continuation and persistence.

For the required structured result:
- status=complete only when every required deliverable is achieved and verified.
- status=active when meaningful work remains; take as much useful action as possible this turn.
- status=blocked only when a specific external condition or missing user decision prevents any
  meaningful progress. Put that exact condition in blocker. The controller requires the same
  blocker on three consecutive turns before it stops.
- Never report paused, budget_limited, or usage_limited; the controller owns those states.
- summary must state what changed and what remains. evidence must contain concrete checks.
- Use an empty blocker string unless status is blocked.
"""


class GoalRunner:
    def __init__(self, store: GoalStore, runtime: Path):
        self.store = store
        self.runtime = runtime
        self.child: subprocess.Popen | None = None
        self.stop_requested = False
        self._old_handlers: dict[int, object] = {}

    def _signal(self, signum, _frame) -> None:
        self.stop_requested = True
        child = self.child
        if child is not None and child.poll() is None:
            try:
                os.killpg(child.pid, signal.SIGINT)
            except ProcessLookupError:
                pass

    def _install_handlers(self) -> None:
        for signum in (signal.SIGINT, signal.SIGTERM):
            self._old_handlers[signum] = signal.getsignal(signum)
            signal.signal(signum, self._signal)

    def _restore_handlers(self) -> None:
        for signum, handler in self._old_handlers.items():
            signal.signal(signum, handler)
        self._old_handlers.clear()

    def command_for(self, row: sqlite3.Row, prompt: str) -> list[str]:
        command = [str(self.runtime)]
        if row["model"]:
            command.extend(["--model", row["model"]])
        if row["agent"]:
            command.extend(["--agent", row["agent"]])
        if bool(row["yolo"]):
            command.append("--dangerously-skip-permissions")
        if row["conversation_id"]:
            command.extend(["--conversation", row["conversation_id"]])
        command.extend(
            [
                "--output-format",
                "stream-json",
                "--json-schema",
                json.dumps(RESULT_SCHEMA, separators=(",", ":")),
                "-p",
                prompt,
            ]
        )
        return command

    def run_turn(self, row: sqlite3.Row) -> tuple[dict | None, str | None, str | None, int, float]:
        prompt = render_prompt(row)
        command = self.command_for(row, prompt)
        started = time.monotonic()
        result_event = None
        conversation_id = row["conversation_id"]
        print(
            f"[wow-agy goal] turn {int(row['turns_used']) + 1} 시작 "
            f"(tokens {int(row['tokens_used']):,})",
            file=sys.stderr,
            flush=True,
        )
        self.child = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=None,
            text=True,
            bufsize=1,
            start_new_session=True,
        )
        assert self.child.stdout is not None
        for line in self.child.stdout:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                print(f"[wow-agy goal] 잘못된 stream-json: {line.rstrip()}", file=sys.stderr)
                continue
            event_name = event.get("event")
            if event_name == "init":
                conversation_id = event.get("conversation_id") or conversation_id
            elif event_name == "step_update":
                step = event.get("step_update") or {}
                if step.get("state") == "DONE" and step.get("step_type") == "tool":
                    tool = step.get("tool_name") or (step.get("tool_info") or {}).get("name")
                    if tool:
                        print(f"[tool] {tool}", file=sys.stderr, flush=True)
            elif event_name == "result":
                result_event = event.get("result") or {}
                conversation_id = result_event.get("conversation_id") or conversation_id
        return_code = self.child.wait()
        self.child = None
        elapsed = time.monotonic() - started

        if result_event is None:
            return None, conversation_id, f"agy가 result 이벤트 없이 종료했습니다 (exit {return_code}).", 0, elapsed
        usage = result_event.get("usage") or {}
        tokens = int(usage.get("total_tokens") or 0)
        if result_event.get("status") != "SUCCESS":
            error = result_event.get("error") or f"agy status={result_event.get('status')}"
            return None, conversation_id, str(error), tokens, elapsed
        structured = result_event.get("structured_output")
        if not isinstance(structured, dict):
            return None, conversation_id, "agy 응답에 structured_output이 없습니다.", tokens, elapsed
        if structured.get("status") not in {"active", "complete", "blocked"}:
            return None, conversation_id, "agy 응답의 goal status가 올바르지 않습니다.", tokens, elapsed
        return structured, conversation_id, None, tokens, elapsed

    @staticmethod
    def print_turn_result(result: dict) -> None:
        summary = str(result.get("summary", "")).strip()
        evidence = result.get("evidence") or []
        if summary:
            print(summary)
        if evidence:
            print("Evidence:")
            for item in evidence:
                print(f"- {item}")
        if result.get("status") == "blocked" and result.get("blocker"):
            print(f"Blocker: {result['blocker']}")
        sys.stdout.flush()

    def run(self, goal_id: str) -> sqlite3.Row:
        row = self.store.claim_runner(goal_id)
        self._install_handlers()
        try:
            while row["status"] == "active" and not self.stop_requested:
                result, conversation_id, error, tokens, elapsed = self.run_turn(row)
                if result is not None:
                    self.print_turn_result(result)
                row = self.store.record_turn(
                    goal_id,
                    conversation_id=conversation_id,
                    tokens=tokens,
                    elapsed=elapsed,
                    result=result,
                    error=error,
                )
                if error:
                    print(f"[wow-agy goal] {error}", file=sys.stderr)
                    break
                if row["status"] == "active":
                    print(
                        f"[wow-agy goal] 계속: turn {int(row['turns_used']) + 1}",
                        file=sys.stderr,
                        flush=True,
                    )
            if self.stop_requested:
                self.store.set_paused_after_interrupt(goal_id)
                row = self.store.by_id(goal_id)
        finally:
            self._restore_handlers()
            self.store.release_runner(goal_id)
        return self.store.by_id(goal_id)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wow-agy goal",
        description="Codex-style persistent goals for wow-agy",
    )
    parser.add_argument("--runtime", help=argparse.SUPPRESS)
    subparsers = parser.add_subparsers(dest="command")

    start = subparsers.add_parser("start", help="새 목표를 만들고 실행")
    start.add_argument("objective", nargs="+")
    start.add_argument("--tokens", "--token-budget", type=int, dest="token_budget")
    start.add_argument("--model")
    start.add_argument("--agent")
    start.add_argument("--no-yolo", action="store_true")

    status = subparsers.add_parser("status", help="현재 목표 확인")
    status.add_argument("--json", action="store_true", dest="json_output")

    subparsers.add_parser("pause", help="현재 목표 일시정지")

    resume = subparsers.add_parser("resume", help="현재 목표 재개")
    resume.add_argument("--tokens", "--token-budget", type=int, dest="token_budget")

    edit = subparsers.add_parser("edit", help="현재 목표 수정")
    edit.add_argument("objective", nargs="+")

    subparsers.add_parser("clear", help="현재 목표 연결 해제")

    history = subparsers.add_parser("history", help="이 디렉터리의 목표 기록")
    history.add_argument("--json", action="store_true", dest="json_output")
    return parser


def normalized_argv(argv: list[str]) -> list[str]:
    commands = {"start", "status", "pause", "resume", "edit", "clear", "history"}
    if not argv:
        return ["status"]
    # Preserve the hidden --runtime option injected by tests or the launcher.
    prefix = []
    while len(argv) >= 2 and argv[0] == "--runtime":
        prefix.extend(argv[:2])
        argv = argv[2:]
    if not argv:
        return [*prefix, "status"]
    if argv[0] not in commands and argv[0] not in {"-h", "--help"}:
        argv = ["start", *argv]
    return [*prefix, *argv]


def runtime_from(args) -> Path:
    value = args.runtime or os.environ.get("WOW_AGY_RUNTIME")
    if not value:
        value = Path.home() / ".local" / "libexec" / "wow-agy-1.6.4-043f28fec0cb" / "agy"
    runtime = Path(value).expanduser()
    if not runtime.is_file() or not os.access(runtime, os.X_OK):
        raise GoalError(f"실행 가능한 wow-agy 런타임이 없습니다: {runtime}")
    return runtime


def current_or_error(store: GoalStore, workspace: str) -> sqlite3.Row:
    row = store.current(workspace)
    if row is None:
        raise GoalError("현재 작업 디렉터리에 목표가 없습니다.")
    return row


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(normalized_argv(list(sys.argv[1:] if argv is None else argv)))
    workspace = str(Path.cwd().resolve())
    store = GoalStore(default_state_path())

    try:
        if args.command == "status":
            print_status(current_or_error(store, workspace), json_output=args.json_output)
            return 0
        if args.command == "history":
            rows = store.history(workspace)
            if args.json_output:
                print(json.dumps([row_as_dict(row) for row in rows], ensure_ascii=False, indent=2))
            else:
                for row in rows:
                    print(
                        f"{row['created_at']}  {row['status']:<14}  "
                        f"{row['goal_id']}  {row['objective']}"
                    )
            return 0
        if args.command == "pause":
            row, runner_pid = store.pause(workspace)
            if runner_pid is not None:
                try:
                    os.kill(runner_pid, signal.SIGINT)
                except ProcessLookupError:
                    pass
            print_status(row)
            return 0
        if args.command == "edit":
            row = store.edit(workspace, " ".join(args.objective))
            print_status(row)
            return 0
        if args.command == "clear":
            row = store.clear(workspace)
            print(f"현재 목표 연결을 해제했습니다: {row['goal_id']}")
            return 0

        runtime = runtime_from(args)
        if args.command == "start":
            model = args.model
            if model is None:
                model = os.environ.get("WOW_AGY_MODEL", "gemini-4-neon-high")
            if model == "off":
                model = None
            agent = args.agent
            if agent is None:
                agent = os.environ.get("WOW_AGY_AGENT")
            if agent == "off":
                agent = None
            yolo = not args.no_yolo and os.environ.get("WOW_AGY_YOLO", "1") != "0"
            row = store.create(
                workspace,
                " ".join(args.objective),
                args.token_budget,
                model,
                agent,
                yolo,
            )
        elif args.command == "resume":
            row = store.resume(workspace, args.token_budget)
        else:
            parser.error("알 수 없는 goal 명령")
            return 2

        print_status(row)
        sys.stdout.flush()
        final = GoalRunner(store, runtime).run(row["goal_id"])
        print("\n[final goal state]")
        print_status(final)
        if final["status"] == "active" and final["last_error"]:
            return 1
        return 0 if final["status"] in GOAL_STATUSES else 1
    except GoalError as error:
        print(f"wow-agy goal: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
