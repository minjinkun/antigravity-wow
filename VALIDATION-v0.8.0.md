# v0.8.0 interactive `/gogo` validation

Date: 2026-12-28

## Design

`/gogo` is a normal Antigravity Skill bundled in the `wow-gogo` plugin. It appears in the interactive slash-command menu and runs inside the conversation opened by bare `wow-agy`.

- `PreInvocation` reads the documented hook payload (`conversationId`, `lastUserInput`, `transcriptPath`, and `cwd`) and creates or restores a goal for that conversation.
- `Stop` inspects only the most recent completed `PLANNER_RESPONSE`, not injected system instructions, before accepting exact goal-ID-bound completion, pause, or blocker markers.
- An active goal returns `{"decision":"continue"}` with an evidence audit, keeping the same internal agent execution loop alive.
- Transcript token counters and timestamps update the persisted budget and elapsed time.
- The same normalized blocker must appear in three distinct response steps; repeated evaluation of one response does not increment the streak.
- State is stored in a mode-0600 SQLite database. Hook failures emit `{}` and fail open instead of breaking ordinary CLI turns.

Antigravity gives built-in commands precedence over user Skills, so the stock `/goal` cannot be replaced through the supported extension API. `/gogo` supplies the stronger behavior without binary-patching the shared command registry.

## Isolation

The launcher exports `WOW_AGY_GOGO=1`. Without that variable the hook returns `{}` before creating state, so the globally discovered plugin is inert in stock `agy` and the Antigravity App. The Skill remains visible there, but it cannot activate persistence or stop interception.

## Reproducible checks

`tests/test_gogo_plugin.py` verifies:

1. goal creation and exact contract injection;
2. internal Stop continuation until a goal-ID-bound completion marker;
3. token accounting, budget termination, and resume with a larger budget;
4. three distinct identical blocker responses before `blocked`;
5. pause as a controller state;
6. no state or hook action outside `wow-agy`;
7. usage-limit errors preserved as `usage_limited` rather than misreported as completion;
8. strict validation by the reviewed Antigravity CLI plugin validator.

The plugin contains one Skill and one hook group and passes `agy plugin validate --strict`.

`tests/test_gogo_plugin_installer.py` verifies clean installation, a reviewed upgrade, status, removal, and refusal to overwrite or remove a user-modified installed plugin.

## Live installed-CLI check

The installed `wow-agy` 1.6.4 launcher was started in print mode with an actual `/gogo` slash command and `gemini-4-hydrogen-low`. The objective prohibited file changes, required exactly one `pwd`, deliberately withheld the completion marker on the first stopping attempt, and required completion only after hook continuation.

- `/gogo` resolved through the installed Skill and `PreInvocation` created a conversation-bound goal.
- The agent ran `pwd` exactly once and emitted an intermediate checkpoint.
- `Stop` returned `continue`; the same user turn resumed internally and completed without a second command.
- The final CLI envelope remained `num_turns: 1`, while the goal database recorded `continuation_count: 1`, `status: complete`, 19,759 tokens, and the matching conversation ID.
- The transcript contained two WOW Gogo system injections and three planner responses, confirming the continuation occurred inside the original CLI execution rather than through a second headless process.

The disposable conversation was matched by exact UUID with `agy conversations clean --dry-run`, deleted, and its temporary state directory moved to trash after validation.
