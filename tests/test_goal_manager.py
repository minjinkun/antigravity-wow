import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import goal_manager


FAKE_RUNTIME = r'''#!/usr/bin/env python3
import json
import os
from pathlib import Path
import sys

counter_path = Path(os.environ["FAKE_GOAL_COUNTER"])
try:
    count = int(counter_path.read_text(encoding="utf-8")) + 1
except FileNotFoundError:
    count = 1
counter_path.write_text(str(count), encoding="utf-8")

args_path = os.environ.get("FAKE_GOAL_ARGS")
if args_path:
    with Path(args_path).open("a", encoding="utf-8") as output:
        output.write(json.dumps(sys.argv[1:]) + "\n")

conversation_id = "fake-conversation"
print(json.dumps({
    "event": "init",
    "conversation_id": conversation_id,
    "init": {"cwd": os.getcwd(), "tools": ["run_command"]},
}), flush=True)
print(json.dumps({
    "event": "step_update",
    "step_update": {
        "conversation_id": conversation_id,
        "state": "DONE",
        "step_type": "tool",
        "tool_name": "run_command",
    },
}), flush=True)

behavior = os.environ.get("FAKE_GOAL_BEHAVIOR", "complete_after_two")
if behavior == "usage_limit":
    payload = {
        "conversation_id": conversation_id,
        "status": "ERROR",
        "error": "usage limit reached for test account",
        "usage": {"total_tokens": 5},
    }
elif behavior == "blocked":
    payload = {
        "conversation_id": conversation_id,
        "status": "SUCCESS",
        "structured_output": {
            "status": "blocked",
            "summary": "Waiting for the same external input.",
            "evidence": ["The fixture reports the same missing input."],
            "blocker": "Required fixture is unavailable",
        },
        "usage": {"total_tokens": 20},
    }
elif behavior == "active":
    payload = {
        "conversation_id": conversation_id,
        "status": "SUCCESS",
        "structured_output": {
            "status": "active",
            "summary": "Made progress but work remains.",
            "evidence": ["One test step completed."],
            "blocker": "",
        },
        "usage": {"total_tokens": 60},
    }
else:
    final = count >= 2
    payload = {
        "conversation_id": conversation_id,
        "status": "SUCCESS",
        "structured_output": {
            "status": "complete" if final else "active",
            "summary": "Finished." if final else "First step finished.",
            "evidence": ["fixture check passed"],
            "blocker": "",
        },
        "usage": {"total_tokens": 60},
    }

print(json.dumps({"event": "result", "result": payload}), flush=True)
'''


@unittest.skipIf(os.name == "nt", "The legacy shell goal controller is Linux-only")
class GoalManagerIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.runtime = self.root / "fake-agy"
        self.runtime.write_text(FAKE_RUNTIME, encoding="utf-8")
        self.runtime.chmod(0o755)
        self.state = self.root / "state" / "goals.sqlite3"
        self.counter = self.root / "counter"
        self.arguments = self.root / "args.ndjson"

    def tearDown(self):
        self.temporary.cleanup()

    def run_manager(self, arguments, behavior="complete_after_two", check=True):
        environment = dict(
            os.environ,
            WOW_AGY_GOAL_STATE=str(self.state),
            WOW_AGY_RUNTIME=str(self.runtime),
            WOW_AGY_MODEL="off",
            WOW_AGY_YOLO="0",
            FAKE_GOAL_COUNTER=str(self.counter),
            FAKE_GOAL_ARGS=str(self.arguments),
            FAKE_GOAL_BEHAVIOR=behavior,
        )
        return subprocess.run(
            [sys.executable, str(ROOT / "goal_manager.py"), *arguments],
            cwd=self.workspace,
            env=environment,
            check=check,
            capture_output=True,
            text=True,
        )

    def status(self):
        result = self.run_manager(["status", "--json"])
        return json.loads(result.stdout)

    def test_automatically_continues_and_resumes_same_conversation(self):
        result = self.run_manager(["start", "finish", "the", "fixture"])
        self.assertIn("[final goal state]", result.stdout)
        status = self.status()
        self.assertEqual(status["status"], "complete")
        self.assertEqual(status["turns_used"], 2)
        self.assertEqual(status["tokens_used"], 120)
        self.assertEqual(status["conversation_id"], "fake-conversation")
        calls = [json.loads(line) for line in self.arguments.read_text().splitlines()]
        self.assertNotIn("--conversation", calls[0])
        self.assertIn("--conversation", calls[1])
        self.assertEqual(calls[1][calls[1].index("--conversation") + 1], "fake-conversation")

    def test_token_budget_stops_before_another_turn(self):
        self.run_manager(
            ["start", "--tokens", "50", "stay", "active"], behavior="active"
        )
        status = self.status()
        self.assertEqual(status["status"], "budget_limited")
        self.assertEqual(status["turns_used"], 1)
        self.assertEqual(status["tokens_used"], 60)

    def test_same_blocker_requires_three_consecutive_turns(self):
        self.run_manager(["start", "wait", "for", "fixture"], behavior="blocked")
        status = self.status()
        self.assertEqual(status["status"], "blocked")
        self.assertEqual(status["blocked_streak"], 3)
        self.assertEqual(status["turns_used"], 3)

    def test_usage_limit_has_a_distinct_status(self):
        self.run_manager(["start", "hit", "quota"], behavior="usage_limit")
        status = self.status()
        self.assertEqual(status["status"], "usage_limited")
        self.assertIn("usage limit", status["last_error"])

    def test_pause_edit_resume_and_clear_state_machine(self):
        store = goal_manager.GoalStore(self.state)
        workspace = str(self.workspace.resolve())
        row = store.create(workspace, "old objective", 100, None, None, False)
        paused, runner = store.pause(workspace)
        self.assertIsNone(runner)
        self.assertEqual(paused["status"], "paused")
        edited = store.edit(workspace, "new objective")
        self.assertEqual(edited["objective"], "new objective")
        resumed = store.resume(workspace, 200)
        self.assertEqual(resumed["status"], "active")
        self.assertEqual(resumed["token_budget"], 200)
        paused, _ = store.pause(workspace)
        cleared = store.clear(workspace)
        self.assertEqual(cleared["goal_id"], row["goal_id"])
        self.assertIsNone(store.current(workspace))


if __name__ == "__main__":
    unittest.main()
