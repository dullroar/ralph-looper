# Ralph baseline

Both observations use the archived agent-engineering tree at
`706620e7d02aa93c354da26cda1c89ec5bb1db7e` on GitHub-hosted Ubuntu.
The feature push and the PR ran the same full workflow on this head.
The active main ruleset requires explicit success of controls, check and
runner-tests and requires the branch to be current. Keep those names.

| CI event | Job | Seconds | Result |
| --- | --- | ---: | --- |
| pull_request | [check](https://github.com/dullroar/ralph-looper/actions/runs/48997566170/job/150706309022) | 14 | success |
| pull_request | [runner-tests](https://github.com/dullroar/ralph-looper/actions/runs/48997566170/job/150706309272) | 492 | success |
| pull_request | [controls](https://github.com/dullroar/ralph-looper/actions/runs/48997566170/job/150706309346) | 11 | success |
| push | [controls](https://github.com/dullroar/ralph-looper/actions/runs/48997543548/job/150706236386) | 12 | success |
| push | [check](https://github.com/dullroar/ralph-looper/actions/runs/48997543548/job/150706236689) | 14 | success |
| push | [runner-tests](https://github.com/dullroar/ralph-looper/actions/runs/48997543548/job/150706236697) | 441 | success |

## PR runner timings

| Step | Seconds |
| --- | ---: |
| End-to-end test with a fake agent | 24 |
| Test fanout | 26 |
| Test report | 1 |
| Test check_records | 1 |
| Test secret_guard | 6 |
| Require PowerShell and test the PowerShell driver | 46 |
| Test target preflight | 71 |
| Test the long-run replay | 147 |
| Test explain batch | 2 |
| Test resume and amendment | 143 |
| Test the runbook | 17 |
| Test the review cycle | 6 |

The current full context and secret commands appear in both controls and
check. The tracked-file and PR-range secret scans have different inputs.
Keep both scans, with one producer each. The long-run replay and the
resume-amendment suite dominate individual module time. Treat the
two workflow runs above as same-head observations, not paired
before-and-after timings.
