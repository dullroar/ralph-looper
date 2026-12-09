---
gist: "Read me when: you need a small example of two parallel producers and one verifier."
---

# Plan: parallel producers and one verifier

Copy this folder to `plans/parallel-plan` in a scratch repository. All paths below start at the repository root. All steps are script steps, so no model runs.

| Step | Generator input | Output that the step owns | Depends on |
| --- | --- | --- | --- |
| `01-api` | `plans/parallel-plan/src/api.csv` | `plans/parallel-plan/fragments/api.json` | None |
| `02-web` | `plans/parallel-plan/src/web.csv` | `plans/parallel-plan/fragments/web.json` | None |
| `03-verify` | the two fragments | `plans/parallel-plan/out/registry.json` | `01-api`, `02-web` |

No step has the sources or `tools/registry.py` in `touches`. Thus a worker cannot change an input or an expectation to pass its gate.
