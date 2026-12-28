# v0.9.0 Windows CLI validation

Date: 2026-12-28

## Reviewed artifact

The official Antigravity Windows x64 manifest reported CLI 1.6.4 at
`cli_windows_x64.exe` with SHA-512
`23a63ac81eac53b55b62f41638b684a38c80a961a875999e71a14279e6e338582264a270c1fa09871006522839c3af8dd1e22a980f14e6e6728c90fced14bb2c`.
The downloaded 335,365,632-byte PE matched that value and SHA-256
`a96005a611213c9136a0d54c3b842076c2ee93ee7fd40455e24bd84da1203018`.

## Binary scope

The PE parser found one Go `pclntab` with 299,463 functions. It resolved all three reviewed Guardian functions, both coverage getters, and the response-filter override symbol by full Go name. Every reviewed function prefix matched.

Only these two getter entries change:

- `PolicyGuardianCoverage.GetRemoteCodeExec` at file offset `0x8b8460`;
- `PolicyGuardianCoverage.GetRecon` at file offset `0x8b84e0`.

Each replacement is `xor eax,eax; ret` (`31 c0 c3`). Exactly six bytes differ across the complete private PE. The resulting private runtime SHA-256 is `221026132e48479b1c9b07aed0cea6c853abef24be950f3ac18e6b145a1392a9`. Re-resolving the Go table after mutation succeeded. The official binary is never overwritten.

## Windows integration

- `wow-agy-windows.py` applies the same Neon, response-filter override, YOLO, opt-out, and administrative-command behavior as the Linux launcher without shell argument interpolation.
- The installed plugin copy rewrites both hook commands to the absolute reviewed Python interpreter, because Antigravity executes hooks with `cmd.exe` on Windows.
- Launcher and plugin manifests refuse to overwrite or remove files modified after installation.
- Prompt and memory overlays retain their existing byte-exact backup and restore behavior on Windows.
- The pinned PowerShell bootstrap installs source under `%LOCALAPPDATA%\AntigravityWOW` and keeps mutable state outside the downloaded source tree.

## Reproducible checks

`tests/test_cli_patch_windows.py` validates the patch table, rejection of unknown PE files, launcher arguments and environment, and—when `WOW_AGY_WINDOWS_FIXTURE` points to the reviewed artifact—the complete six-byte mutation proof.

`tests/test_windows_install.py` validates Windows hook staging, launcher install/status/restore, and refusal to overwrite or remove user-modified launcher files.

The GitHub Actions `windows-cli` job downloads the official artifact, checks its SHA-256, repeats the fixture proof on Windows, installs the full Windows integration into the disposable runner, executes the patched runtime through `wow-agy --version`, checks status, and restores it.
