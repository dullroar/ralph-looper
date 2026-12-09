# Baseline of the plan preflight rollout

This record has aggregate counts and public examples only. The per-repository inventory is outside Git.

## Source pin

| Item | Value |
| --- | --- |
| Template commit | `11adb408ed5b43cc79aca476c6a4cdb1eac663c9` |
| Checker blob | `f2c2fb7b840ceb1cc3473712e821b760d21a9c3d` |
| Checker SHA-256 | `c9d3809c2913d2dd372876ab2e97b29f6bb911f6d97ca7b639aecd65c99b51dd` |
| Test file SHA-256 | `b82eb7e636a007b5d7deb066bd629be5a5219cca02f9830621b46df328842997` |
| Fixtures | 17 files, combined SHA-256 `470b9a91d3f8f765abde9e32ae5cb959e751b26b9327434eecfbb17505397d0a` |

The [pin file](../fleet/pin.json) has the digest of each file. The combined value is the SHA-256 of one line `<path> <sha256>` for each fixture, in path order.

## Inventory

| Item | Value |
| --- | --- |
| Snapshot observed | 2026-12-09T01:49:18Z |
| Inventory frozen | 2026-12-09T03:05:30Z |
| Runner revision | `32cf86a9360a0367e65c9bea646a973897b5ae43` |
| Snapshot SHA-256 | `fba4dd309787a5e064249746033d2062a3554b31d50a99ea8d79f7cce4474e21` |
| Inventory SHA-256 | `d6f47671e359545f887342340228a20d74ac8f47d5f1a019ae79d2a93d7cc71a` |
| Pilot wave SHA-256 | `5cf3786f9a9961cefcbe3666f4e8d2d47cac4d5885a7d4f2edbd73b26517b583` |

| Disposition | Count |
| --- | --- |
| Already current | 1 |
| Ready for adoption | 23 |
| Outstanding: active plan | 3 |
| Outstanding: remote not readable without operator credentials | 4 |
| Outstanding: local default branch differs from the remote | 2 |
| Outstanding: archived | 2 |
| Total identities | 35 |

The source repository, `repo-template`, is the one current target. Its proof ran at the remote head. The parent repository, `ralph-looper`, is outstanding because this plan is active. The proposed pilot is `compliance_poc` and `agent-context`.

Three snapshot identities are not in the generated workspace registry. No registry name is absent from the snapshot. The inventory takes visibility from the snapshot.

An earlier freeze counted a template folder of plans as an active plan. The tool now ignores that folder. The earlier inventory stays in the runtime history.

## Owner decisions (step 07b)

After the pilot ran, the owner made two decisions about one more repository. First, adopt the checker in it now, although its active plan has not started. Second, add it to the pilot. The owner keeps the decision record outside Git. The tools read it, and the `inventory` and `wave pilot` gates accept a pilot of three only when it authorizes the third target.

A read-only run of the `inventory` gate on the current runtime freeze shows 35 identities: 1 current, 29 ready, 5 outstanding, pilot 2. The operator must refreeze with `render.py reconcile --operator --refreeze` before the decision has an effect. The counts above are from the earlier freeze and stay as they are.

## Observed results

| Command | Result |
| --- | --- |
| `python3 plans/run-reliability/fleet/test_rollout.py` | 8 tests pass (4 added by step 07b) |
| `python3 plans/run-reliability/fleet/check_rollout.py inventory` | Exit 0: 35 identities, pilot 2 |
| `lib/fanout.py ready` on the pilot wave | 2 targets ready |
| `lib/fanout.py ready` on a scratch wave of all ready targets | 23 targets ready |
| Pinned checker with `--all` in the checkout of each ready target | Exit 0 in 23 targets |

No child plan ran on a real target. Step 08 does the first real run. The `ready` check does not run the child steps.

## Resume

The runtime files are in `$RALPH_WORK/ralph-looper/run-reliability/rollout/`. The [rollout tools](../fleet/README.md) give the commands. Before step 08, the operator can reconcile with credentials, then confirm or replace the pilot.
