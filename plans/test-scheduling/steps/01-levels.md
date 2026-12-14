---
id: 01-levels
status: pending
depends_on: []
touches:
  - lib/levels.py
  - tests/test_levels.py
  - docs/test-levels.md
  - docs/README.md
lane: none
gate: python3 tests/test_levels.py && python3 scripts/check_context.py
claimed_by: ""
claimed_at: ""
evidence: ""
---

# Define the test-level declaration and decide the owed level

## Change

Write `lib/levels.py` with the Python standard library only. It implements the section "The declaration" of the [design](../design.md).

- `validate FILE`: check `schema_version`, the level names, the required `levels.full`, the types of each key and each `escalate` and `contract` rule. An unknown key or level is an error. Exit 0 for a valid file, 1 for an invalid file, 2 for a file that it cannot read.
- `owed FILE [--test-level LEVEL] PATH...`: print the level that a step owes for these changed paths, the rule that asks for it, and if the rule has `compare_ids`. The highest level wins. A change to the declaration file itself owes `full`. Use the path rules of `lib/pick_step.py` for globs. Do not write a second matcher.
- `digest FILE`: print the SHA-256 of the file and of the command list of each level.
- `show FILE LEVEL`: print the commands, the timeout, `exclusive` and `ids` of one level as JSON, for the drivers.
- A file that is missing is not an error for `owed`: it prints `focused` and a `missing-declaration` flag.

Write `docs/test-levels.md`: the format, one complete example, each rule of the design, and the notice for a target without the file. Add the file to `docs/README.md`. Record the Python version of the host in this file, for assumption A1.

Test with fixture text in the test file: valid files, each kind of invalid file, a rule for each sensitive group (shared fixtures, test discovery, security controls, test infrastructure), two rules that match one path, a path that matches no rule, the declaration file as a changed path, and a `test_level` that is higher and lower than the rule.

## Do not change

The drivers. `lib/pick_step.py`. The gate.

## Done when

The gate passes. Record the revision, the commands, the results and each skipped check in this file.

## Resume notes

(none)
