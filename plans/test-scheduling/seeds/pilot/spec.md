# test-levels: specification

The requirements come from the pilot table of the parent plan `test-scheduling` in `ralph-looper` (rollout, "The pilot").

## Requirements

### R1. The audit records the base and the full suite

- The record has the base commit, the Python version, the CI commands, the suite time of three runs and the test IDs of the full suite.
- Acceptance check: the gate of `p01-audit`. The three ID lists are equal.

### R2. The repository declares its test levels

- `test-levels.toml` and a parity test. Full is the Docker suite and is exclusive. Regression is the host-side test command, if the audit finds one that runs without Docker.
- Acceptance check: the gate of `p02-declare`. The validator and the parity test pass. The IDs of the full level equal the audit.

### R3. The paired measurement is recorded

- The fixture plan runs two times in scratch clones with a fake agent: the full command in each gate, then the new schedule, three repeats each.
- Acceptance check: the gate of `p03-measure`. Both sets of counts and times are recorded. A result without a gain is recorded as it is.

### R4. Faults are caught at the planned point, and exclusive checks do not overlap

- In a scratch clone: the shared-fixture fault and the cross-step fault, and two exclusive checks started at the same time.
- Acceptance check: the gate of `p04-probe`.

### R5. The plan head is accepted with fresh evidence

- The full level runs on the child head through the new driver.
- Acceptance check: the gate of `p05-verify`. The verdict is `fresh`. The existing checks of the repository pass.

## Limits

The executor changes only the files in the `touches` of its step. The executor does not weaken a check, change a gate, push or publish.
