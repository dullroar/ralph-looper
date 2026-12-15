#!/usr/bin/env bash
# Run me when: I changed ralph-looper.ps1 and want to prove the PowerShell driver routes steps
# (one agent step, one script step, one operator step). Uses a scratch repo and a fake agent.
# If pwsh is not on PATH, it prints "PowerShell test NOT RUN: pwsh not installed" and exits 0.
set -euo pipefail
if ! command -v pwsh >/dev/null 2>&1; then
  echo "PowerShell test NOT RUN: pwsh not installed"
  exit 0
fi
HERE="$(cd "$(dirname "$0")/.." && pwd)"
# An inherited override (for example from an outer loop) wins over AGENT_CMD and starts a real agent.
unset ${!AGENT_CMD_@} LOCAL_AGENT_CMD
TMP="$(mktemp -d)"; [ -n "${KEEP:-}" ] || trap 'rm -rf "$TMP"' EXIT; echo "tmp=$TMP"
export RALPH_WORK="$TMP/work" AGENT_CMD="bash $HERE/tests/fake-agent.sh" RALPH_AGENT=claude
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.com GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.com
export FAKE_SLEEP=0 MAX_ATTEMPTS=1
fail() { echo "FAIL: $*"; exit 1; }
R="$TMP/demo"; mkdir -p "$R/plans/pw/steps"; cd "$R"; git init -q -b main
echo "# goal" > plans/pw/goal.md; printf -- '---\ngist: "Read me when: test"\n---\n# plan\n' > plans/pw/plan.md
printf 'gate_shell: bash\nmax_attempts: 1\n' > plans/pw/loop.yaml
step() {  # step ID GATE EXTRA
  printf -- '---\nid: %s\nstatus: pending\ndepends_on: []\ntouches:\n  - %s.out\nlane: none\ngate: %s\n%s---\n# %s\n' \
    "$1" "$1" "$2" "${3:-}" "$1" > "plans/pw/steps/$1.md"
}
step 01-agent "test -f 01-agent.out"
step 02-script "test -f 02-script.out" $'agent: script\nrun: echo made by script > 02-script.out\n'
step 03-op "test -f $TMP/marker" $'agent: operator\n'
git add -A; git commit -q -m init
LOOP=(pwsh -NoProfile -File "$HERE/ralph-looper.ps1" -Repo "$R" -Plan pw)

[ "$(pwsh -NoProfile -File "$HERE/ralph-looper.ps1" -Capabilities | paste -sd ' ' -)" = \
  "step-agent operator-step script-step local-agent gate-from-plan-branch touches-enforced early-stop evidence-records test-levels checkpoints exclusive-checks" ] || fail "capabilities"

echo "== 1. agent and script steps done; operator step waits (exit 12) =="
rc=0; "${LOOP[@]}" > "$TMP/run1.out" 2>&1 || rc=$?
[ "$rc" = 12 ] || { cat "$TMP/run1.out"; fail "exit $rc, expected 12"; }
# this target has no plan checker: a visible notice (tests/test_target_preflight.py has the other cases)
grep -q 'preflight: NOTICE: .* has no scripts/plan_preflight.py' "$RALPH_WORK/demo/pw/driver.out" || fail "no missing-checker notice"
for s in 01-agent 02-script; do
  git show "plan/pw:plans/pw/steps/$s.md" | grep -q '^status: done' || { cat "$TMP/run1.out"; fail "$s not done"; }
done
git show plan/pw:02-script.out | grep -q 'made by script' || fail "script output not merged"
grep -q 'waiting for operator: 03-op' "$RALPH_WORK/demo/pw/driver.out" || fail "no waiting message"
grep -q '"agent":"script"' "$RALPH_WORK/demo/pw/ledger.jsonl" || fail "no script ledger line"
[ ! -e "$RALPH_WORK/demo/pw/attempts/03-op" ] || fail "operator wait counted an attempt"

echo "== 2. operator action done: the step passes =="
touch "$TMP/marker"
rc=0; "${LOOP[@]}" > "$TMP/run2.out" 2>&1 || rc=$?
[ "$rc" = 0 ] || { cat "$TMP/run2.out"; fail "exit $rc, expected 0"; }
git show plan/pw:plans/pw/steps/03-op.md | grep -q 'operator step, driver-verified' || fail "operator evidence wrong"
outcome() {  # outcome PLAN STEP [key=JSON]... : check the last outcome record of STEP
  local pl="$1"; shift
  python3 -I "$HERE/tests/test_report.py" --check-outcome "$RALPH_WORK/demo/$pl/ledger.jsonl" "$@" || { cat "$RALPH_WORK/demo/$pl/driver.out"; fail "outcome record of $pl"; }
}
outcome pw 01-agent 'stage="merge"' 'disposition="merged"' 'gate="pass"' gate_exit=0 worker_exit=0 launched=true
outcome pw 02-script 'route="script"' 'stage="merge"' 'disposition="merged"' worker_exit=0
outcome pw 03-op 'stage="merge"' 'disposition="merged"' launched=false worker_exit=null
grep '"kind": "outcome"' "$RALPH_WORK/demo/pw/ledger.jsonl" | grep -q '"disposition": "wait"' || fail "no operator wait record"

echo "== 3. outcome records of failed attempts =="
plan2() {  # plan2 PLAN ID GATE [LOOP.YAML LINES] [STEP FRONT MATTER LINES]
  mkdir -p "plans/$1/steps"; echo "# goal" > "plans/$1/goal.md"
  printf -- '---\ngist: "Read me when: test"\n---\n# plan\n' > "plans/$1/plan.md"
  printf 'gate_shell: bash\nmax_attempts: 1\n%s' "${4:-}" > "plans/$1/loop.yaml"
  printf -- '---\nid: %s\nstatus: pending\ndepends_on: []\ntouches:\n  - %s.out\nlane: none\ngate: %s\n%s---\n# %s\n' \
    "$2" "$2" "$3" "${5:-}" "$2" > "plans/$1/steps/$2.md"
}
plan2 nonzero 01-z "exit 7"
plan2 gatetime 01-t "sleep 20" $'gate_timeout_minutes: 0.02\n'
plan2 slowagent 01-w "test -f 01-w.out" $'step_timeout_minutes: 0.02\n'
plan2 outside 01-x "test -f 01-x.out"
plan2 editgate 01-e "test -f 01-e.out"
plan2 secret 01-k "test -f 01-k.out"
plan2 conflict 01-m "test -f 01-m.out"
plan2 nolocal 01-n "test -f 01-n.out" "" $'agent: local\n'
plan2 gateerr 01-s "echo from-stdout; echo only-on-stderr >&2; exit 5"
git add -A; git commit -q -m plans
printf '#!/usr/bin/env bash\ncat > /dev/null\nexit 3\n' > "$TMP/fail-agent.sh"
printf '#!/usr/bin/env bash\ncat > /dev/null\nsleep 20\n' > "$TMP/slow-agent.sh"
cat > "$TMP/secret-agent.sh" <<'AGENT'
#!/usr/bin/env bash
cat > /dev/null
{ printf '%s\n' "-----BEGIN ""PRIVATE KEY-----"; echo "QUJDREVGR0hJSktMTU5PUFFSU1RVVldYWVo="; printf '%s\n' "-----END ""PRIVATE KEY-----"; } > "${RALPH_STEP}.out"
git add -A && git commit -q -m "fake: ${RALPH_STEP}"
printf '{"result":"done","total_cost_usd":0.01}\n'
AGENT
cat > "$TMP/conflict-agent.sh" <<'AGENT'
#!/usr/bin/env bash
cat > /dev/null
echo "from the step" > 01-m.out; git add -A; git commit -q -m "fake: step"
P="$RALPH_WORK/demo/conflict/worktrees/_plan"
echo "from the plan" > "$P/01-m.out"; git -C "$P" add 01-m.out; git -C "$P" commit -q -m "fake: plan"
printf '{"result":"done","total_cost_usd":0.01}\n'
AGENT
run_plan() {  # run_plan PLAN [ENV...] : one batch; output in $TMP/<plan>.out
  local pl="$1"; shift
  env "$@" pwsh -NoProfile -File "$HERE/ralph-looper.ps1" -Repo "$R" -Plan "$pl" -MaxIterations 1 > "$TMP/$pl.out" 2>&1 || true
}
not_merged() { git show "plan/$1:$2.out" >/dev/null 2>&1 && fail "$1: work of a failed step merged"; return 0; }

run_plan nonzero AGENT_CMD="bash $TMP/fail-agent.sh; exit \$LASTEXITCODE"
outcome nonzero 01-z 'stage="gate"' 'disposition="failed"' gate_exit=7 gate_timeout=false worker_exit=3 worker_timeout=false
grep -q 'gate FAILED (gate exit 7, worker exit 3,' "$RALPH_WORK/demo/nonzero/driver.out" || fail "gate and worker exit not separate"
not_merged nonzero 01-z
run_plan gatetime
outcome gatetime 01-t 'stage="gate"' gate_exit=124 gate_timeout=true worker_exit=0 merged_head=null
not_merged gatetime 01-t
run_plan slowagent AGENT_CMD="bash $TMP/slow-agent.sh"
outcome slowagent 01-w 'stage="gate"' worker_exit=124 worker_timeout=true gate_exit=1 gate_timeout=false
run_plan outside FAKE_MODE=outside
outcome outside 01-x 'stage="scope"' 'disposition="failed"' 'gate="pass"' gate_exit=0 merged_head=null
not_merged outside 01-x
run_plan editgate FAKE_MODE=editgate
outcome editgate 01-e 'stage="contract"' 'changed_keys=["gate"]' 'gate="none"' gate_exit=null
not_merged editgate 01-e
run_plan secret AGENT_CMD="bash $TMP/secret-agent.sh"
outcome secret 01-k 'stage="secret-guard"' 'disposition="failed"' 'gate="pass"' merged_head=null
not_merged secret 01-k
run_plan conflict AGENT_CMD="bash $TMP/conflict-agent.sh"
outcome conflict 01-m 'stage="merge"' 'disposition="failed"' 'gate="pass"' merged_head=null
NOLOCAL_PATH="$(printf '%s' "$PATH" | tr ':' '\n' | while IFS= read -r d; do [ -n "$d" ] && [ ! -e "$d/local-coder-agent" ] && printf '%s:' "$d"; done)"
run_plan nolocal PATH="${NOLOCAL_PATH%:}"
outcome nolocal 01-n 'stage="route"' 'disposition="unavailable"' launched=false worker_exit=null

echo "== 4. the gate log has stdout, then stderr =="
run_plan gateerr
outcome gateerr 01-s 'stage="gate"' 'disposition="failed"' gate_exit=5 gate_timeout=false
GLOG="$RALPH_WORK/demo/gateerr/logs/gate-01-s.out"
grep -q 'only-on-stderr' "$GLOG" || fail "gate stderr is not in the gate log"
[ "$(paste -sd ' ' "$GLOG")" = "from-stdout only-on-stderr" ] || fail "gate log: wrong content or order"
[ ! -e "$GLOG.err" ] || fail "separate gate stderr file"
echo "== 4b. evidence records: one for each driver gate (tests/test_driver_evidence.py has the full cases) =="
ev_count() { python3 -I -c 'import sys; print(sum(1 for l in open(sys.argv[1]) if l.strip()))' "$RALPH_WORK/demo/$1/evidence.jsonl"; }
[ "$(ev_count nonzero)" = 1 ] || fail "nonzero: expected 1 evidence record"
[ "$(ev_count pw)" = 4 ] || fail "pw: expected 4 evidence records (agent, script, operator wait, operator pass)"
git show plan/pw:plans/pw/steps/01-agent.md | grep -Eq '^evidence: gate passed [0-9-]+ at tree [0-9a-f]{12} \(driver-verified\)$' || fail "step evidence has no tree"
echo "== 5. early stop: a stop, a repair and a kill between the failed attempt and its decision =="
python3 -I "$HERE/tests/test_retry_policy.py" --driver pwsh --only smoke > "$TMP/early.out" 2>&1 || { cat "$TMP/early.out"; fail "early-stop cases (PowerShell driver)"; }
echo "== 6. the owed level before the merge (tests/test_escalation.py has the cases) =="
python3 -I "$HERE/tests/test_escalation.py" --driver pwsh > "$TMP/escalation.out" 2>&1 || { cat "$TMP/escalation.out"; fail "owed-level cases (PowerShell driver)"; }
echo "== 7. regression checkpoints, acceptance and -Check (tests/test_checkpoint.py has the cases) =="
python3 -I "$HERE/tests/test_checkpoint.py" --driver pwsh > "$TMP/checkpoint.out" 2>&1 || { cat "$TMP/checkpoint.out"; fail "checkpoint cases (PowerShell driver)"; }
echo "PASS (PowerShell)"
