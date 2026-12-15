---
id: 14c-pilot-exclusive-probe
status: done
depends_on: [14b-pilot-tools-repair]
touches:
  - plans/archive/test-scheduling/pilot/common.py
  - plans/archive/test-scheduling/pilot/probe.py
  - tests/test_pilot_tools.py
lane: none
gate: python3 tests/test_pilot_tools.py && python3 scripts/check_context.py
claimed_by: claude claude-sonnet-5-5
claimed_at: "2026-12-15T05:42:32Z"
evidence: gate passed 2026-12-15 (driver-verified)
---

# Measure exclusive checks from the evidence records, not from extra commands

## Why

The orchestrator added this step during the run. In the pilot child (`vips_mcp`, step `p04-probe`), the exclusive probe still adds commands to `levels.full.commands` (`exclusive_commands`: a start mark, the full commands, `sleep`, an end mark). The full level runs the Docker suite, and that suite runs the target's parity test, which compares `levels.full.commands` with the hosted workflow. Three parity tests fail, so every exclusive check exits 13 and the probe cannot report overlaps. Step 14b removed the other changes of the declaration. This one is left.

## Change

In `plans/archive/test-scheduling/pilot/probe.py` (and `common.py` if a helper belongs there):

- The exclusive probe never changes `test-levels.toml`. It runs `--check full` on clones with the target declaration as it is: one check alone, then two checks from two drivers at the same time.
- Read each check from the evidence record that the driver writes (`evidence_rows`, `kind: manual`, `level: full`). Compute its interval: end from the record time, start as end minus the sum of the command durations (`commands[].ms`). Confirm in `lib/checkpoint.py` and `lib/evidence.py` when the record time is taken, and state the rule in a comment. If the precision of the record time is one second, say so in the record.
- Count overlaps between the two concurrent checks from those intervals. Report the lock wait of each check from `conditions.lock_wait_ms`, the duration alone, and the durations under load.
- Remove the mark script, `PILOT_MARK`, `PILOT_LOG` and `--hold` if nothing else needs them. Keep the record lines that the pilot gate reads: `exclusive-overlaps: <n>`, `exclusive-lock-wait-ms: ...`, `exclusive-duration-alone-seconds: ...`, `exclusive-duration-under-load-seconds: ...`, `exclusive-exits: ...`.
- Keep the fixture probe and the cross probe as they are.

In `tests/test_pilot_tools.py`: the scratch target has the parity-style test of step 14b. The exclusive probe must finish on it with exit 0 for each check and `exclusive-overlaps: 0`. Add a test where two intervals overlap (from crafted records) so that the overlap count cannot pass by accident. Keep the existing tests.

## Do not change

The seed of the pilot child. The gate. The runner outside `plans/archive/test-scheduling/pilot/`.

## Done when

The gate passes. Record the revision, the commands, the results and each skipped check in this file.

## Resume notes

Done. Base revision `fefc396`.

- `probe.py`: the exclusive probe no longer changes `test-levels.toml`. It runs `--check full` alone, then twice at the same time, and reads each check from its `manual`/`full` evidence record. `interval()` takes the end from `ts` and the start as end minus `sum(commands[].ms)`. `lib/evidence.py` `write_record` sets `ts` (UTC, whole seconds, cut down) after the commands, the test IDs and `drop_tree` (`lib/checkpoint.py`). So the precision is one second. `overlaps()` ignores an overlap of one second or less. The record has a new line `exclusive-interval-source`. Removed: the mark script, `PILOT_MARK`, `PILOT_LOG`, `--hold` and the `exclusive-hold-seconds` line. `common.set_level_commands` stays (tested, no longer used by the tools).
- `tests/test_pilot_tools.py`: removed `--hold` from the calls. Replaced the "lock wait above 500 ms" check (it needed the hold) with exit and source checks. Added `test_overlaps_are_counted_from_the_intervals_of_the_records` (crafted records, one real overlap).
- Commands and results: `python3 tests/test_pilot_tools.py` (18 tests, OK); `python3 scripts/check_context.py` (all ok).
- Skipped: no run on the real pilot child (`vips_mcp`). Risk: a clash shorter than one second can stay hidden. Next verification: run `probe.py` on the pilot child.
