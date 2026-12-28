# v0.7.0 persistent goal validation

Date: 2026-12-28

## Scope

`wow-agy goal` implements the earlier shell-level Codex-style persistent goal controller outside the reviewed Antigravity CLI binary. The native Antigravity `/goal` remains unchanged. v0.8.0 adds the preferred in-TUI `/gogo` path; this document retains validation for the shell controller. The controller uses the documented `stream-json` result stream, JSON-schema structured output, token usage counters, and `--conversation` resume flag.

## State model

- One current goal per resolved working directory.
- Durable statuses: `active`, `paused`, `blocked`, `usage_limited`, `budget_limited`, `complete`.
- Optional positive token budget; actual usage may cross the boundary within the final allowed turn, and no new turn starts after the boundary is reached.
- A blocker becomes terminal only after the same normalized blocker is returned on three consecutive turns.
- A concurrent user pause takes precedence over model output. Linux PID start ticks prevent a recycled PID from being signalled as the runner.
- `Ctrl+C` interrupts the child process group and preserves an unfinished goal as paused.
- State is stored in a mode-0600 SQLite database under the user's state directory.

## Reproducible tests

`tests/test_goal_manager.py` drives the real controller against a deterministic fake Antigravity stream and verifies:

1. automatic second-turn continuation using the same conversation ID;
2. token-budget termination before another turn;
3. three consecutive identical blockers before `blocked`;
4. distinct `usage_limited` handling;
5. pause, edit, resume, budget update, and clear transitions.

`tests/test_cli_patch.py` also verifies that the launcher dispatches only the shell-level `goal` subcommand to the controller while preserving the reviewed runtime and response-filter environment.

The complete public regression suite passed: 21 archive tests, 5 permission-profile tests, 5 prompt-overlay tests, 6 memory tests, 4 agent-overlay tests, 3 native binary tests, 13 CLI tests, 5 goal-controller tests, 1 installed-client test, 13 renderer checks, and 9 native UI checks.

## Live reviewed-runtime check

The installed 1.6.4 WOW runtime was exercised in a disposable directory with a mode-0600 disposable goal database and `gemini-4-hydrogen-low`. The objective prohibited file changes and required one `pwd` invocation plus exact working-directory verification.

- The stream reported one `run_command` tool call.
- The structured result marked the goal `complete` after one turn.
- The controller recorded a real Antigravity conversation ID, 19,868 total tokens, 13 seconds, the command output, and its verification evidence.
- The disposable directory was moved to the desktop trash after validation.

The installed launcher and goal-manager files were then compared byte-for-byte with this repository, and `install-wow-agy.sh status` reported both as installed.

## Boundaries

The controller does not modify the Antigravity binary, model requests, account entitlement, server policy, quota, or Guardian coverage. Normal `wow-agy` and the built-in TUI `/goal` continue through the existing launcher path. The controller cannot continue through an unavailable account or service; it records recognizable quota failures as `usage_limited` and preserves other errors without claiming completion.
