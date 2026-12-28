# Antigravity WOW

Antigravity WOW is a build-pinned, reversible patch toolkit for Google Antigravity. It combines the Linux `wow-agy` runtime, a Windows native Guardian patch, an additive security-research prompt overlay, and the downstream Korean UI patch. Unknown versions and hashes are rejected.

The project changes local client behavior only. It does not change Google service policy, model entitlements, or quotas. Browser, credential, and network protections are outside the native patch scope.

This repository started from `kimyoohan/antigravity-korean-ui`. It retains 3,352 exact Korean UI translations and 368 dynamic patterns while adding reviewed CLI and native patching tools. See the [r3 validation](VALIDATION-r3.md), [Korean UI verification](VALIDATION-native-context-20261129.md), and [attribution](NOTICE.md).

## Linux CLI

The reviewed target is Antigravity CLI 1.6.4 for Linux amd64. The installer preserves the official `agy` binary and creates a private runtime after checking its full hash, three Guardian functions, two selectively disabled coverage getters, and the independent response-filter override path.

```bash
./install-wow-agy.sh
wow-agy login
wow-agy
```

`wow-agy` keeps Antigravity's normal main agent and adds a short security-engineering rule. It also installs a managed personal narrative in `~/.gemini/GEMINI.md`, recording the user's student background, cybersecurity-research direction, reverse-engineering and game-security learning goals, and technical communication preferences. This is user-global context, so the official `agy` and Antigravity App under the same home also load it. Existing global memory is backed up and restored byte-identically. The launcher defaults to `gemini-4-neon-high`, the reviewed CLI's response-filter override, and `--dangerously-skip-permissions`; running `wow-agy` is sufficient. The private runtime disables only the reviewed `recon` and `remote_code_exec` coverage getters while retaining local secret, file, destructive-action, supply-chain, and post-execution protections. Use `WOW_AGY_RELAX_CONTENT=0 WOW_AGY_YOLO=0 wow-agy` to disable both launcher defaults and return to `auto` execution. Account model availability and server-side policy remain unchanged. See the [0.6.2 validation](VALIDATION-v0.6.2.md).

### Interactive persistent `/gogo`

Launch the normal TUI and invoke `/gogo` in its prompt. No separate headless process or second terminal is involved. Antigravity does not let user skills override built-in commands, so the native `/goal` remains available and the stronger controller is exposed under its own slash command:

```bash
wow-agy
```

```text
/gogo Make every test pass and report concrete verification evidence
/gogo --tokens 200000 Find the regression and verify the fix
/gogo status
/gogo pause
/gogo edit Revised completion criteria
/gogo resume
/gogo resume --tokens 300000
/gogo clear
```

The goal belongs to the current Antigravity conversation ID. A `PreInvocation` hook creates and restores state, while a `Stop` hook continues the same internal execution loop until the exact completion protocol succeeds. It distinguishes `active`, `paused`, `blocked`, `usage_limited`, `budget_limited`, and `complete`; the same blocker must appear in three distinct responses before becoming terminal. Resuming the same conversation after restarting the CLI retains the goal.

State is stored in `~/.local/state/wow-agy/gogo.sqlite3` with mode `0600`. The plugin is globally discoverable, but its hooks require the `WOW_AGY_GOGO=1` environment set only by `wow-agy`, so stock `agy` and the Antigravity App remain unaffected. Account entitlements, quotas, server response policy, and tool protections remain unchanged.

For a conversation that was already open during installation, run `/skills reload` once or open a new `wow-agy` conversation so `/gogo` appears in the command list.

## Windows CLI: wow-agy + `/gogo`

On Windows 10/11 x64, this pinned PowerShell bootstrap installs the official Antigravity CLI and Python 3.12 when absent, then installs the reviewed private runtime, additive rule, user memory, launcher, and `/gogo` plugin:

```powershell
irm https://raw.githubusercontent.com/minjinkun/antigravity-wow/v0.9.1/bootstrap-wow-agy-windows.ps1 | iex
```

Open a new PowerShell or Command Prompt and run `wow-agy login`, followed by `wow-agy`. The interactive `/gogo` commands are the same as on Linux.

The Windows port accepts only the complete official x64 CLI 1.6.4 SHA-256 `a96005a611213c9136a0d54c3b842076c2ee93ee7fd40455e24bd84da1203018`. It preserves the official `agy.exe` and runs a private copy under `%LOCALAPPDATA%\agy\wow`. ARM64 and unknown releases are rejected.

```powershell
& "$env:LOCALAPPDATA\AntigravityWOW\source\install-wow-agy-windows.ps1" status
& "$env:LOCALAPPDATA\AntigravityWOW\source\install-wow-agy-windows.ps1" restore
```

## Windows App installation

Install Python 3.10 or newer. Finish ongoing work, close Antigravity and run from this repository folder:

```powershell
python patch.py status
python patch.py prepare
python patch.py install
```

Reopen the App after `installed`. Default installation: `%LOCALAPPDATA%\Programs\Antigravity`. Pass `--app-dir 'D:\Apps\Antigravity'` to each command for another installation. Backups are stored in `.patch-state/<actual-app-version>/`. Keep that root when upgrading an older patch; `--state-dir` selects another root.

## Apply on the next launch after an update

0.3.1 removes resident monitoring and sign-in startup. Install Python 3.10+ and extract the Windows release ZIP into a permanent folder, preserving `.patch-state` backups. Existing0.3.0 users first run its `disable-auto.ps1` before replacing the executable.

```powershell
.\install-auto.ps1
.\auto.ps1 status
```

Use the **Antigravity 한국어** shortcut created on the desktop and Start menu. It checks once, patches a compatible update before App startup and exits. Status reports `mode:on_launch`, `watcher_running:false`, `startup_registered:false`. Unchanged archives are not replaced.

The official updater's immediate restart launches the original executable directly. If it opens in English, close it and reopen with the Korean shortcut. No updater event monitor or background polling is installed. Existing work is never terminated.

Rust owns the one-shot controller and typed `status/apply/configure/restore/launch/batch` domain. Python still transforms ASAR and JavaScript localizes UI. [Detailed guide](AUTO-PATCH.md)

## Disable and restore

```powershell
.\disable-auto.ps1
```

Then close the App and restore its byte-identical version original:

```powershell
python patch.py restore
```

Preserve `.patch-state` for recovery. Unknown installed archives are not overwritten. Re-enable with `install-auto.ps1`.

## Development

```powershell
npm ci --ignore-scripts --no-audit --no-fund
python tests/run_checks.py
cargo test --manifest-path auto-patch/Cargo.toml --locked
cargo build --manifest-path auto-patch/Cargo.toml --release --locked
python tests/test_auto.py auto-patch/target/release/AntigravityKoreanAuto.exe
```

Integration tests use test-owned ASARs, not Google updates or a live account. [Validation](VALIDATION-v0.3.2.md) records the package checks and links to installed-App evidence. User messages, code, terminals, input values and external pages remain protected. Google binaries, backups, credentials and user profiles are excluded from releases.
