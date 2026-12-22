# Antigravity WOW 0.5.0 validation

Validated on 2026-12-22 against Antigravity CLI 1.5.30 for Linux amd64.

## Runtime identity

- Official `agy` SHA-256: `54665b3dac7445b08a0c2807e6db12de03ff5872e3d3adb59f8a0a8b1ead9c78`
- Previous WOW runtime SHA-256: `581201a09f98121a6ca8ad93a2008c2102a92d68ca1a027de506f3d28302d7ee`
- Installed 0.5.0 runtime SHA-256: `54665b3dac7445b08a0c2807e6db12de03ff5872e3d3adb59f8a0a8b1ead9c78`
- Runtime bytes changed from the official binary: `0`
- Migration result: `migrated_guardian_restored`

The installed private runtime and the reviewed official binary are byte-identical.
The official binary itself was not modified.

## Guardian verification

The Go `pclntab` contained 249,145 functions. The following reviewed prefixes
were resolved by symbol name and remained unchanged:

| Function | File offset | Reviewed prefix |
| --- | ---: | --- |
| `config.PolicyGuardianEnabled` | `0xacd3b60` | `493b66107659554889e54883ec284889` |
| `core.IsMonitorEnabled` | `0xbb9d700` | `493b66100f86ab000000554889e54883` |
| `(*Guardian).FailOpenOnError` | `0xbe1b440` | `0fb680f0000000c3cccccccccccccccc` |

`wow-agy` now defaults to `--mode auto`. It does not add
`--dangerously-skip-permissions` unless `WOW_AGY_YOLO=1` is explicitly set.

## Independent response-filter control

The reviewed binary contains exactly one
`AGY_CLI_DISABLE_SAFETY_FILTERING` marker and resolves
`backend.applyDisableSafetyFilteringOverride` at file offset `0xcf193c0`.
`WOW_AGY_RELAX_CONTENT=1` exports that setting without changing Guardian,
permission, sandbox, browser, credential, or data-flow code.

This establishes that the local setting is delivered to the reviewed CLI. It
does not establish that a Google account gateway will honor it for every model
or that server-side policy and model behavior are disabled.

## Regression results

`python3 tests/run_checks.py` passed all 66 public checks:

- 21 archive and installation checks
- 5 permission-profile checks
- 5 prompt-overlay checks
- 3 Windows legacy native-patch checks
- 9 Linux runtime and launcher checks
- 1 reviewed-client scope check
- 13 renderer localization checks
- 9 native UI checks

Additional live installation checks confirmed:

- `guardianProtectionsPreserved: true`
- `legacyGuardianPatchDetected: false`
- `changedByteCount: 0`
- `wow-agy --version`: `1.5.30`
