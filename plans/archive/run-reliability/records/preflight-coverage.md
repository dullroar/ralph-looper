# Preflight coverage record

## Result

The coverage gate passed. The owner excluded two archived repositories. This is not full fleet coverage.

Coverage label (copied from the gate):

> coverage: complete for 33 of 35 repositories; 2 excluded by owner decision

## Counts

| Item | Count |
| --- | --- |
| Discovered | 35 |
| Newly adopted | 32 |
| Already current | 1 |
| Current (total) | 33 |
| Excluded by owner decision (archived) | 2 |
| Outstanding | 0 |

The original denominator is 35. The exclusions are reported apart from the 33 current repositories.

## Source

- Ralph-looper revision checked: `42954b8db7ccefe441c85ea00d4c2329fa9bb3ab`
- Template pin commit: `11adb408ed5b43cc79aca476c6a4cdb1eac663c9` (`plans/run-reliability/fleet/pin.json`)
- SHA-256 of `pin.json`: `6b57f212625ac0e231829c962b5a265b6534c61cd46addbb731f0101f9f4273f`

## Verification command

Run from the root of the step worktree:

```
python3 plans/run-reliability/fleet/check_rollout.py coverage
```

Observed output:

```
coverage: discovered 35, current 33 (newly adopted 32, already current 1), excluded 2, outstanding 0
coverage: complete for 33 of 35 repositories; 2 excluded by owner decision
```

The command exited with code 0. It read the refreshed owner inventory (`operator/owner-inventory-final.json`), compared it with the frozen inventory, and found the same repository IDs. It checked each current repository against its remote default-branch revision, the canonical checker digest and the probe. The checks included the template and the parent target (this repository and the Spanish edition, wave `fleet-08`).

## Notes

- Private identifiers and per-repository operator receipts stay in the protected runtime bundle. They are not in this record.
- Both archived repositories are excluded by an owner decision of 2026-12-09 (step 11a). The gate rejects an exclusion if the repository is no longer archived.
