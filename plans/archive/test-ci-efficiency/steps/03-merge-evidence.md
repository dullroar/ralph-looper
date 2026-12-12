---
id: 03-merge-evidence
status: done
depends_on: [02-ci-inventory]
touches:
  - scripts/prit-lib.sh
  - scripts/prit-04-merge.sh
  - tests/test_prit_ci.py
  - docs/prit.md
lane: none
gate: bash -n scripts/prit-04-merge.sh && bash -n scripts/prit-lib.sh && python3 tests/test_prit_ci.py && python3 scripts/check_context.py
claimed_by: codex gpt-6.1-terra
claimed_at: "2026-12-12T17:06:21Z"
evidence: gate passed 2026-12-12 (driver-verified)
---

# Require current, successful PR evidence

In the existing /prit merge path, require the trusted context workflow's
successful current pull_request run and all named jobs for the exact PR head.
The workflow explicitly checks out that head. Require the current default
branch to be an ancestor of the head so the tested tree is the effective
squash candidate. Recheck the PR head, default base and current base SHA before
the existing SHA-guarded merge request. Keep the normal mergeability and other
applicable commit checks. No branch settings changes.

Use the REST workflow-specific run endpoint, distinguish the latest matching
run and its attempt, and require the exact job names with successful completion
and matching head SHA. Match the PR's repository and head branch on the run,
and its number and refs when association data is present. GitHub can return
an empty pull_requests array. Be explicit about the supported same-repository
default-branch /prit path. Refuse missing or malformed API data, wrong head or
base, a stale run, latest failed rerun, wrong producer, pending, skipped,
neutral, cancelled or failed jobs, and API errors. Never send a merge request
on refusal. Include a green call with expected SHA and an unchanged functional
merge test. Use fixtures and fake gh, with no external writes. Document the
merge check and any race that only GitHub branch rules can eliminate.

Required job names are controls, check and runner-tests.

## Evidence

- The merge helper requires the current workflow run and all three jobs. It
  checks the current base ancestry and rechecks the PR, base, and run attempt.
- Fake REST responses and local Git commits test successful squash merge,
  exact SHA, required jobs, stale and malformed evidence, API errors, existing
  checks, and changes to the base or run during verification.
- Gate: `bash -n scripts/prit-04-merge.sh && bash -n scripts/prit-lib.sh && python3 tests/test_prit_ci.py && python3 scripts/check_context.py`.
