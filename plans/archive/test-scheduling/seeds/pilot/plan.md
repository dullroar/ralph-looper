---
gist: "Read me when: you declare the test levels of the pilot target, or you measure the old and the new test schedule on it."
---

# Plan: declare the test levels of the pilot and measure the gain

This file is the high-level plan. The detail is in `steps/`. Every step is self-contained. Read this file for the shared facts.

## Approach

A step gate proves the change of its step. A broader check runs at the right time, and the driver runs it. The target tells the driver which checks to run in one file, `test-levels.toml`. This plan adds the file, a parity test, and three records that the owner reads: an audit, a paired measurement and a probe with injected faults.

The suite of the target runs in Docker. One run builds an image and uses the Docker daemon of the host, so the full level is `exclusive`. Gates that run the full suite cost the most in the plans of this target.

## Facts

- The tools are in `plans/archive/test-scheduling/pilot/` of the runner: `audit.py`, `measure.py` and `probe.py`. Run them with `python3 -I`. Read their usage in the first lines of each file. A tool writes only in its scratch directory and in the record file that you name. It never changes this repository and needs no credential.
- The runner is in the directory of `RALPH_RUNNER`, or `$REPOS_ROOT/ralph-looper`. Check that `lib/levels.py`, `lib/checkpoint.py`, `lib/evidence.py`, `lib/suite_ids.py` and `plans/archive/test-scheduling/pilot/audit.py` exist there. If one is missing, set the step `blocked`. Do not use another tool in its place.
- Write the scratch files in `$RALPH_WORK` or in a new directory of the system temporary directory. Write each record to a scratch file first, then copy it to `plans/test-levels/records/` with `cp`. Use no personal path in a record: write `<scratch>` and `<runner>`.
- The driver runs each command of a level with `bash -c`, one at a time, in a worktree of the commit. Write each command so that it stands alone.
- A tool record has one `key: value` fact on each line. The gates read those lines. Do not edit a record by hand: run the tool again.
- Do not change `.github/workflows/`, `controls.toml`, the pin or the gate of an existing plan.

## Steps

| Step | Goal | Depends on |
| --- | --- | --- |
| [p01-audit](./steps/p01-audit.md) | Base commit, Python version, CI commands, three run times and equal test IDs. | none |
| [p02-declare](./steps/p02-declare.md) | `test-levels.toml` and a parity test. The full level runs the Docker suite and passes with the audit IDs. | p01 |
| [p03-measure](./steps/p03-measure.md) | The paired measurement: the full command in each gate, then the new schedule. | p02 |
| [p04-probe](./steps/p04-probe.md) | Two injected faults and two exclusive checks at the same time. | p02 |
| [p05-verify](./steps/p05-verify.md) | The full level on the child head through the new driver. The verdict is `fresh`. | p03, p04 |

## Parallelism

None. Each step uses the Docker daemon, and each gate runs `scripts/check_context.py`. Use `jobs: 1`.

Run `python3 scripts/plan_preflight.py plans/test-levels` before the first run. It must pass.

## Risks

- **The report is split by logs.** The audit says `report-split: yes`. Then the `p02-declare` step writes the runner report to its own stream, with the same discovery and exit status. It does not change a test.
- **The IDs of three runs differ.** The audit fails and says which IDs differ. Do not hide it. Set `p01-audit` `blocked` and write the evidence. The owner decides.
- **Criterion 7 is not met.** The record says why. Do not change the measurement to pass. Step 16 of the parent reports the numbers, and the owner decides about the fleet.
- **A fault is not caught at the planned point.** The probe fails. Record the line and set `p04-probe` `blocked`.
- **No regression command that runs without Docker.** Declare only the `full` level. The measurement then has no regression checkpoint, and the record says so. The probe needs a regression command for the cross-step fault, so `p04-probe` is `blocked` and the owner decides.
- **Hosted CI does not run all tests.** Record the gap in the audit notes. Do not add a CI job.
