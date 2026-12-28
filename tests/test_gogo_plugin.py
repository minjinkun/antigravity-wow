import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "wow-gogo"
HOOK = PLUGIN / "scripts" / "gogo_hook.py"
INSTALLED_AGY = Path.home() / ".local" / "bin" / "agy"


class GogoPluginTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.transcript = self.root / "transcript.jsonl"
        self.state = self.root / "gogo.sqlite3"
        self.conversation_id = "11111111-2222-3333-4444-555555555555"

    def tearDown(self):
        self.temporary.cleanup()

    def write_rows(self, rows):
        self.transcript.write_text(
            "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
        )

    def call_hook(self, event, **updates):
        payload = {
            "hookEventName": event,
            "conversationId": self.conversation_id,
            "rootConversationId": self.conversation_id,
            "cwd": str(self.workspace),
            "workspacePaths": [str(self.workspace)],
            "transcriptPath": str(self.transcript),
            "artifactDirectoryPath": str(self.root / "artifacts"),
            "modelName": "fake-model",
            "lastUserInput": "",
        }
        payload.update(updates)
        environment = dict(
            os.environ,
            WOW_AGY_GOGO="1",
            WOW_GOGO_STATE=str(self.state),
        )
        result = subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps(payload),
            text=True,
            capture_output=True,
            check=True,
            env=environment,
            cwd=PLUGIN,
        )
        return json.loads(result.stdout)

    def goal(self):
        connection = sqlite3.connect(self.state)
        try:
            connection.row_factory = sqlite3.Row
            row = connection.execute(
                "SELECT * FROM goals WHERE conversation_id = ?", (self.conversation_id,)
            ).fetchone()
            return dict(row) if row is not None else None
        finally:
            connection.close()

    def start(self, objective="finish the fixture", budget=None):
        command = f"/gogo {objective}"
        if budget is not None:
            command = f"/gogo --tokens {budget} {objective}"
        rows = [
            {
                "type": "USER_INPUT",
                "status": "DONE",
                "step_index": 0,
                "content": f"<USER_REQUEST>\n{command}\n</USER_REQUEST>",
            }
        ]
        self.write_rows(rows)
        output = self.call_hook("PreInvocation", lastUserInput=command, invocationNum=0)
        self.assertIn("injectSteps", output)
        return rows

    def test_start_creates_goal_and_injects_exact_contract(self):
        self.start("verify every test", budget=12345)
        row = self.goal()
        self.assertEqual(row["status"], "active")
        self.assertEqual(row["objective"], "verify every test")
        self.assertEqual(row["token_budget"], 12345)
        self.assertEqual(row["workspace"], str(self.workspace))

    def test_stop_continues_until_exact_completion_marker(self):
        rows = self.start()
        goal_id = self.goal()["goal_id"]
        rows.append(
            {
                "type": "PLANNER_RESPONSE",
                "status": "DONE",
                "step_index": 1,
                "input_tokens": 100,
                "output_tokens": 20,
                "content": "Work remains.",
            }
        )
        self.write_rows(rows)
        output = self.call_hook(
            "Stop",
            executionNum=0,
            terminationReason="NO_TOOL_CALL",
            fullyIdle=True,
            continuationActive=False,
        )
        self.assertEqual(output["decision"], "continue")
        self.assertEqual(self.goal()["continuation_count"], 1)

        rows.append(
            {
                "type": "PLANNER_RESPONSE",
                "status": "DONE",
                "step_index": 2,
                "input_tokens": 50,
                "output_tokens": 10,
                "content": f"All checks passed.\n<!-- GOGO_COMPLETE {goal_id} -->",
            }
        )
        self.write_rows(rows)
        output = self.call_hook(
            "Stop",
            executionNum=1,
            terminationReason="NO_TOOL_CALL",
            fullyIdle=True,
            continuationActive=True,
        )
        self.assertEqual(output, {})
        row = self.goal()
        self.assertEqual(row["status"], "complete")
        self.assertEqual(row["tokens_used"], 180)

    def test_same_blocker_needs_three_distinct_responses(self):
        rows = self.start()
        goal_id = self.goal()["goal_id"]
        for step in (1, 2, 3):
            rows.append(
                {
                    "type": "PLANNER_RESPONSE",
                    "status": "DONE",
                    "step_index": step,
                    "input_tokens": 10,
                    "output_tokens": 5,
                    "content": (
                        "Cannot proceed.\n"
                        f"<!-- GOGO_BLOCKED {goal_id}: fixture is unavailable -->"
                    ),
                }
            )
            self.write_rows(rows)
            output = self.call_hook(
                "Stop",
                executionNum=step - 1,
                terminationReason="NO_TOOL_CALL",
                fullyIdle=True,
                continuationActive=step > 1,
            )
            if step < 3:
                self.assertEqual(output["decision"], "continue")
            else:
                self.assertEqual(output, {})
        row = self.goal()
        self.assertEqual(row["status"], "blocked")
        self.assertEqual(row["blocked_streak"], 3)

    def test_budget_and_pause_are_controller_states(self):
        rows = self.start(budget=50)
        rows.append(
            {
                "type": "PLANNER_RESPONSE",
                "status": "DONE",
                "step_index": 1,
                "input_tokens": 55,
                "output_tokens": 5,
                "content": "Still active.",
            }
        )
        self.write_rows(rows)
        self.assertEqual(
            self.call_hook(
                "Stop",
                executionNum=0,
                terminationReason="NO_TOOL_CALL",
                fullyIdle=True,
                continuationActive=False,
            ),
            {},
        )
        self.assertEqual(self.goal()["status"], "budget_limited")

        rows.append(
            {
                "type": "USER_INPUT",
                "status": "DONE",
                "step_index": 2,
                "content": "<USER_REQUEST>\n/gogo resume --tokens 100\n</USER_REQUEST>",
            }
        )
        self.write_rows(rows)
        output = self.call_hook(
            "PreInvocation", lastUserInput="/gogo resume --tokens 100", invocationNum=1
        )
        self.assertIn("injectSteps", output)
        self.assertEqual(self.goal()["status"], "active")
        self.assertEqual(self.goal()["token_budget"], 100)

        rows.append(
            {
                "type": "USER_INPUT",
                "status": "DONE",
                "step_index": 3,
                "content": "<USER_REQUEST>\n/gogo pause\n</USER_REQUEST>",
            }
        )
        self.write_rows(rows)
        self.call_hook("PreInvocation", lastUserInput="/gogo pause", invocationNum=2)
        self.assertEqual(self.goal()["status"], "paused")

    def test_hook_is_inert_outside_wow_agy(self):
        self.write_rows([])
        environment = dict(os.environ, WOW_GOGO_STATE=str(self.state))
        result = subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps({"hookEventName": "PreInvocation"}),
            text=True,
            capture_output=True,
            check=True,
            env=environment,
            cwd=PLUGIN,
        )
        self.assertEqual(json.loads(result.stdout), {})
        self.assertFalse(self.state.exists())

    def test_quota_error_becomes_usage_limited(self):
        self.start()
        output = self.call_hook(
            "Stop",
            executionNum=0,
            terminationReason="ERROR",
            error="usage limit reached for this model",
            fullyIdle=True,
            continuationActive=False,
        )
        self.assertEqual(output, {})
        row = self.goal()
        self.assertEqual(row["status"], "usage_limited")
        self.assertIn("usage limit", row["last_error"])

    @unittest.skipUnless(INSTALLED_AGY.is_file(), "Antigravity CLI is unavailable")
    def test_plugin_passes_strict_native_validation(self):
        result = subprocess.run(
            [str(INSTALLED_AGY), "plugin", "validate", "--strict", str(PLUGIN), "--json"],
            text=True,
            capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
