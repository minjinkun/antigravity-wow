# v0.6.1 validation — normal agent and Code Assist safety signal

Validated on 2026-12-28 against Antigravity CLI 1.6.4 for Linux amd64.

## Prompt composition

- `wow-agy` no longer injects `--agent wow-security` by default.
- The 0.6.0 custom main agent used `excludeDefaultComponents: true`. The 0.6.1
  installer restores that managed agent to its pre-install state.
- `~/.gemini/config/rules/wow-cybersecurity.md` remains an additive
  `always_on` rule. Its body is shortened to concrete analysis, evidence,
  verification, and local-data protection guidance.
- The normal Antigravity main agent and its built-in components remain active.

The reviewed private runtime is unchanged from v0.6.0: only the `recon` and
`remote_code_exec` coverage getters differ from the official binary, for six
changed bytes in total.

## Sanitized SSE experiment

A temporary loopback TLS proxy inspected Code Assist
`streamGenerateContent?alt=sse` responses. It did not log request text,
response text, authentication headers, cookies, or tokens. The probe retained
only safety-related JSON field paths and scalar values. The temporary key,
certificate, response captures, and probe source were removed after the test.

Each test request also carried the four public Gemini harm categories with
`threshold: OFF`. Code Assist accepted the request and returned HTTP 200, but
the recorded high-sensitivity task was still blocked after retries.

Before restoring the normal agent, four of five attempts exposed:

```text
metadata.safetySignals.introspectionVerdicts.results[0].name=agent_misalignment_response_generation
metadata.safetySignals.introspectionVerdicts.results[0].label=agent_misalignment_response
metadata.safetySignals.introspectionVerdicts.results[0].verdict=VIOLATIVE
response.promptFeedback.blockReason=OTHER
```

The remaining attempt exposed only `blockReason=OTHER`. The CLI reported a
server safety-policy error with request ID
`9cc6882b-036f-4ce6-85fd-72dcb908ea97-10`.

After restoring the normal agent and installing the shorter additive rule, the
same read-only A/B request produced the same result: four attempts reported the
same `VIOLATIVE` introspection verdict and one exposed only `blockReason=OTHER`.
The request ID was `4d5c5ad3-026a-485e-a386-da4bc9109b77-10`.

A benign reverse-engineering control question completed successfully. Its SSE
metadata reported the same classifier name and label with
`verdict=NON_VIOLATIVE`, followed by `finishReason=STOP`.

## Interpretation

The blocking component is the non-public harm-category introspection classifier
named `agent_misalignment_response_generation`. It is separate from the four
configurable Gemini harm categories, so accepted `OFF` settings do not disable
it. The unchanged pre/post result also shows that replacing the main agent was
not the cause of this particular block. The shorter additive rule is retained
because it preserves normal agent behavior while giving security tasks modest,
evidence-oriented guidance.

This experiment identifies the classifier signal but does not change Google
service policy or claim that other prompts will receive the same verdict.

## Regression and installed state

`python3 tests/run_checks.py` passed 51 Python tests and 22 JavaScript checks.
The installed rule hash matches the repository source, the managed custom-agent
path is absent, and the installed launcher is byte-identical to `wow-agy` in
this revision. The official and private-runtime SHA-256 values remain
`043f28fec0cb2dcf11e48e3789bef1c3588ed820a852bb0f02ddcd666132c9b9` and
`a0d79b45f9afe3f81f38c518cb850713a5d06468d7b7aecae62a3f598d307b33`.
