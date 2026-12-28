---
name: gogo
description: >-
  Start or manage a persistent goal that keeps working and verifying inside the
  current interactive wow-agy conversation. Invoke explicitly as /gogo.
disable-model-invocation: true
---

# Persistent goal mode

The user explicitly invoked `/gogo`. The WOW Gogo lifecycle hook owns goal
persistence and continuation for this conversation. Follow the system message
injected by that hook, including its exact goal ID and completion protocol.

For a new objective, work autonomously until every requested deliverable is
verified against real output. Do not stop merely because one implementation
attempt or one response is finished.

At the end of a response:

- Emit the exact completion marker supplied by the hook only when the entire
  objective is achieved and verified.
- Emit the exact blocked marker supplied by the hook only when a concrete
  external condition prevents meaningful progress. State one concise blocker.
- Emit the pause marker when the user explicitly asks to stop or pause.
- Otherwise leave the goal active; the Stop hook will audit and continue it.

Management forms are `/gogo status`, `/gogo pause`, `/gogo resume`,
`/gogo edit <objective>`, and `/gogo clear`. A new goal can optionally use
`/gogo --tokens <positive-integer> <objective>`; a budget-limited goal can use
`/gogo resume --tokens <larger-total-budget>`.
