# Plan preflight

`scripts/plan_preflight.py` checks the steps of a plan before a run. It finds latent overlaps of `touches` and shared lanes between steps that can run at the same time.

## Check one plan

```bash
python3 scripts/plan_preflight.py plans/<plan>
```

Replace `<plan>` with the name of the plan folder. The command exits with a non-zero code if it finds a problem.

## Check all plans

```bash
python3 scripts/plan_preflight.py --all
```

This checks every `plans/*/` folder that has a `steps/` folder. It skips `plans/archive/`. CI runs this command in the `check` job of `.github/workflows/context.yml`.

## Show harmless findings

Add `--notes` to show harmless overlaps and shared lanes.

## Source

The file `scripts/plan_preflight.py` is an exact copy from the template. Do not edit it here.
