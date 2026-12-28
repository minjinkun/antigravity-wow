# Antigravity WOW 0.5.1 validation

Validated on 2026-12-28.

## Launcher defaults

The launcher regression probe confirmed that an unqualified `wow-agy` run:

- selects `gemini-4-neon-high`
- exports `AGY_CLI_DISABLE_SAFETY_FILTERING=1`
- passes `--dangerously-skip-permissions`
- does not add `--mode auto` while YOLO is active

`WOW_AGY_RELAX_CONTENT=0` removes the filter override, including an inherited
value. `WOW_AGY_YOLO=0` removes the permission shortcut and restores
`--mode auto`. Explicit `--model`, `--mode`, and sandbox arguments still take
precedence.

All 66 public regression checks passed through `python3 tests/run_checks.py`.

## Installed runtime observation

The local private runtime had updated from the pinned 1.5.30 build to 1.6.4:

- observed SHA-256: `043f28fec0cb2dcf11e48e3789bef1c3588ed820a852bb0f02ddcd666132c9b9`
- reported version: `1.6.4`
- Go function count: `271499`
- safety-filter environment marker count: `1`
- `backend.applyDisableSafetyFilteringOverride`: `0xe167a60`
- `config.PolicyGuardianEnabled`: unchanged reviewed prefix at `0xbae99e0`
- `core.IsMonitorEnabled`: unchanged reviewed prefix at `0xcb93800`
- `guardian.(*Guardian).FailOpenOnError`: present at `0xcda6f20`

The 1.5.30 hash-pinned installer correctly refused to overwrite this unknown
runtime. The runtime was preserved, and only the byte-matching `wow-agy`
launcher was installed. These observations establish symbol presence; they do
not promote 1.6.4 to a fully reviewed installer target.
