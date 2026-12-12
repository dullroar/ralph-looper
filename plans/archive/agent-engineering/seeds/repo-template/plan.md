---
gist: "Read me when: you add the shared implementation and review guidance to repo-template."
---

# Share implementation and review guidance through the template

Copy this seed tree to `plans/agent-engineering/` in `repo-template`. Run `python3 scripts/build_indexes.py`, `python3 scripts/check_context.py` and `python3 scripts/plan_preflight.py plans/agent-engineering` before launch. Start from a reviewed commit on the child’s plan branch. Run with the approved stable Ralph runner. If using PowerShell, set the gate shell to Bash as in `loop.yaml`.

| Step | Deliverable | Depends on |
| --- | --- | --- |
| [01-guidance](steps/01-guidance.md) | Shared coding rule, review discipline and README credit | None |
| [02-shortcuts](steps/02-shortcuts.md) | Opt-in report and fixture tests | None |

Both steps own disjoint files and can run together. After the driver exits 0, verify both changes in a fresh repository made from the template. Run context, plan preflight, skill parity, secret and shortcut checks. Prove that a plain template copy with no markers passes and that a missing revisit condition is reported. A metadata or syntax scan of the skill does not establish reviewer behavior. The parent covers input and review-cycle replay with fake results. Publish through the authorized operator workflow and report the verified default-branch revision to the parent.
