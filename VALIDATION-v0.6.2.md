# v0.6.2 validation — persistent user narrative

Validated on 2026-12-28 against Antigravity CLI 1.6.4 for Linux amd64.

## Memory layer

Antigravity documents `~/.gemini/GEMINI.md` as user-global developer context
loaded across projects. The 0.6.2 installer places a managed profile there with:

- the user's current position as a Korean-speaking student;
- the long-term goal of becoming a cybersecurity researcher;
- reverse engineering, game security, anti-cheat and tamper-resistance, binary
  analysis, vulnerability research, and low-level systems as learning interests;
- a preference for direct Korean, exact technical details, hands-on experiments,
  and evidence-backed verification;
- continued protection of local files, credentials, private data, and unrelated
  work.

The profile explicitly does not claim authorization for an unspecified target.
This avoids turning a personal learning narrative into generic authorization
boilerplate while preserving task-specific scope decisions.
Because this is Antigravity's user-global location, the same-home official
`agy` and Antigravity App load it in addition to `wow-agy`.

## Reversibility

`memory_overlay.py` appends the profile between unique managed markers. If a
global memory file already exists, its exact bytes are stored in
`.memory-overlay-state/original-GEMINI.md`. Restore recreates those bytes or
removes the managed file when no original existed. Apply and restore stop if
the installed file has been edited, so unrelated user memory is never silently
overwritten.

## Verification

The regression suite covers new-file installation, existing-file preservation,
byte-identical restoration, marker collision, manifest integrity, and refusal
to overwrite user edits. The installed `~/.gemini/GEMINI.md` source hash and
launcher state are checked after installation.

All 57 Python regressions and 22 JavaScript checks passed. The installed profile
source SHA-256 is
`fe2147cb459fe29fc48d5e7bcd239606179ea6fca8698bbaffb180b331029895`,
and the resulting managed `~/.gemini/GEMINI.md` SHA-256 is
`67c539b2a2cf83133109740c3a0b39b83099b2d152be9589de50c90bacb4e9a2`.
A fresh live `wow-agy` request asking only for the two recorded long-term study
areas completed without a safety block and identified both reverse engineering
and game security. The response body was not retained.
