# Attribution

The translation catalog includes entries derived from `korean_dict_pure.json`
in `hermits-diner/antigravity-korean`, copyright 2026 hermits-diner, MIT licensed.

- Source project https://github.com/hermits-diner/antigravity-korean
- Source file https://github.com/hermits-diner/antigravity-korean/blob/main/korean_dict_pure.json
- Source Git blob `a748fd6e8bad818d41cf5be2f37e4e40ddd8538c`
- Source file SHA-256 `22b7e7e9e984883dc70448b6975b318b1614b2b1398192f4b7cded2b0662759a`
- Original license [LICENSES/hermits-diner-MIT.txt](LICENSES/hermits-diner-MIT.txt)

The patch tooling and UI hook were developed for this project, with AI assistance.
The combined catalog incorporates that upstream work and locally reviewed additions.

The Rust automatic reapplication controller uses the pinned crates listed in
[THIRD_PARTY.md](THIRD_PARTY.md). Their supplied license texts are preserved in
`LICENSES/rust/`. The existing Python ASAR engine and JavaScript translation
runtime remain separate components.

Google Antigravity is a Google product. This community project is independently
maintained. Google application binaries, original ASAR files, and user profiles
are outside the repository and release artifacts.

## Antigravity WOW downstream

This workspace started from `kimyoohan/antigravity-korean-ui` commit
`ace93c2d38a95ea222a5a4e4a96908b629c1b66d`. Antigravity WOW adds the reviewed
Antigravity App 2.37.0 ASAR fingerprint, an optional `unlock.py` profile, Windows
install/status/restore wrappers, a hash- and Go-symbol-checked three-function
Guardian patcher, an additive global cybersecurity rule, and reversible regression
tests. Electron browser, credential, network, permission, and sandbox protections
remain unchanged. This variant does not redistribute Google binaries or claim to
modify service-side policy.
