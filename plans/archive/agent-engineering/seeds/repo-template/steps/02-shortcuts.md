---
id: 02-shortcuts
status: pending
depends_on: []
touches:
  - docs/shortcuts.md
  - docs/README.md
  - scripts/list_shortcuts.py
  - scripts/AGENTS.md
  - tests/test_list_shortcuts.py
  - .github/workflows/context.yml
lane: none
gate: python3 tests/test_list_shortcuts.py && python3 scripts/build_indexes.py --check && python3 scripts/check_context.py
---

# Report intentional shortcuts and their revisit conditions

Use a single source comment convention. For example, `# shortcut: load all rows | revisit: input exceeds 100 MB`. Each marker names a deliberate limitation and an observable condition that justifies review. Document the supported comment forms for Python, shell, PowerShell and common `//` source files, with clear scope for the first release.

Implement `scripts/list_shortcuts.py` with Git and the Python standard library. Read tracked text files with supported source extensions. Honor explicit repository-relative path filters. Skip binary files and paths outside the repository. Produce a stable, sorted report with relative file, line, limitation and revisit condition. Report malformed markers with their locations. A clean tree with no markers is valid. Provide an explicit check mode that fails on malformed markers. Describe that mode as opt-in for a target repository. Run the scanner’s tests in template CI.

Test valid, absent and malformed markers in a scratch Git repository, including empty revisit conditions, ignored or binary files, and a path filter that selects no tracked source files. Mutate a valid sample to remove the condition and show that check mode fails for the intended reason. Run the clean case as well. Link the short guide from `docs/README.md` and regenerate the scripts index. Record the gate result and report example.
