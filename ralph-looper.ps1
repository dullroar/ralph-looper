# Run me when: I am on Windows (or want PowerShell) and I want to run, resume, pause or check the
# steps of a plan in a repository that uses the repo-template layout. Same behavior as `ralph-looper` (bash).
#
# Usage: ./ralph-looper.ps1 -Repo PATH -Plan NAME [-Agent claude|codex|copilot|local] [-Jobs N]
#                           [-OnLimit wait|handoff] [-MaxIterations N]
#        ./ralph-looper.ps1 -Repo PATH -Plan NAME -Status | -Pause | -Resume
#        ./ralph-looper.ps1 -Capabilities   (print the supported features, one a line)
#        ./ralph-looper.ps1 -Repo PATH -Plan NAME -Reconcile STEP -PlanHead SHA -Reason TEXT [-VerifyOnly]
#        ./ralph-looper.ps1 -Repo PATH -Plan NAME -ReconcileStatus STEP   (read-only)
#        ./ralph-looper.ps1 -Repo PATH -Plan NAME -Evidence   (read-only: the evidence status of the plan head)
#        ./ralph-looper.ps1 -Repo PATH -Plan NAME -Check regression|full   (run a level on the plan head now)
#
# A step can name its executor in front matter: `agent:` (claude, codex, copilot, local, script,
# operator), `fallback:` and `run:` (for script steps). See docs/routing.md. The driver reads
# gate, touches, agent, fallback and run from the plan branch, and rejects changes outside touches.
#
# Needs: PowerShell 7, git, python (python or python3 on PATH), and the agent CLI.
# Work directory: $env:RALPH_WORK or $HOME/repo-work, then <repo>/<plan>/ (never inside the repo).
# Gate commands run with PowerShell by default. Set `gate_shell: bash` in plans/<plan>/loop.yaml
# for gates written for bash. The `run:` command of a script step uses the same shell.
# AGENT_CMD (if set) replaces the command of the -Agent executor. AGENT_CMD_<NAME> (for example
# AGENT_CMD_CODEX) replaces the command of one named agent. Both run with `pwsh -Command` and read
# the prompt on stdin. The local agent: LOCAL_AGENT_CMD (a command and arguments, separated by
# spaces) if set, else `local-coder-agent` on PATH. It gets the same arguments as claude.
# A retained step worktree does not start again if the plan changed its contract (AMENDED STEP) or if
# it is not eligible now (HELD STEP). See lib/resume_step.py.
# Before a dispatch, the driver runs scripts/plan_preflight.py of the target, as committed on the plan
# branch. A conflict or a checker error starts no worker (exit 11). See lib/target_preflight.py.
# -Reconcile moves one stopped, clean step to an amendment that is committed on the plan branch. SHA is
# the reviewed plan head. It starts no worker. The next run resumes the step. With -VerifyOnly it also
# runs the gate, scope, secret and merge checks now. A failed check uses no attempt and the step stays
# open. -ReconcileStatus shows the state, also after a conflict or an interruption.
# Exit codes of -Reconcile: 0 done, 2 bad arguments, 3 a loop runs, 11 refused or a check failed.
# After a failed attempt, lib/retry.py decides if a retry can help. If not, the driver blocks the step at once,
# records the disposition `escalated` with a reason, and prints `NEEDS ORCHESTRATOR: <step>: <reason>`.
# Each driver gate writes one evidence record (level focused) to evidence.jsonl in the work directory, and
# the gate time to the usage ledger. The step evidence names the checked tree. See lib/evidence.py.
# -Evidence prints the report of `lib/evidence.py status` for the plan head. It starts no worker and runs no gate.
# test-levels.toml is read from the plan commit of the step, never from the step worktree. It is checked before a
# dispatch (an invalid file starts no worker: exit 11; a missing file gives a notice one time for each run). After the
# gate and the scope check, a step that owes the regression or full level runs it before the merge (lib/usage.py
# --escalate), with the log logs/check-<step>-<level>.out and an evidence record of kind escalation. A failed
# owed check fails the attempt at the stage `escalation`. -Reconcile -VerifyOnly runs it too.
# Between batches, with the driver lock held and no worker running, lib/checkpoint.py decides if a regression checkpoint
# is due: `regression_every` merged steps (loop.yaml, default 0) since the last fresh record, or a merged step that ran
# its owed level beside batch peers. The level runs in a detached worktree of the plan head (WORK/checkpoint/tree) and
# writes an evidence record of kind checkpoint. A failure runs the level on each merge since the last fresh record,
# prints `CHECKPOINT FAILED: regression at <commit>; first failing merge: <step> <commit>; log: <file>`, starts no
# worker, counts no attempt and exits 13. The next run checks again and goes on only after a pass.
# When all steps are done and the target has test-levels.toml, the driver looks for a fresh acceptance record (kind
# acceptance, level full, tree of the plan head). Without one it runs the full level with its test IDs. A pass prints
# `ACCEPTED: full at <commit> tree <tree>` (exit 0). A failure prints `ACCEPTANCE FAILED` and exits 13.
# -Check LEVEL runs a level on the plan head now (record of kind manual). Exit 0 or 13. It starts no worker.
# A level with exclusive = true runs under exclusive.lock in the runtime root (RALPH_WORK): one holder for the host. An owed
# exclusive level waits until the other steps of the batch have finished their work, then takes the lock (lib/checkpoint.py
# escalate). Checkpoints, acceptance and -Check take the lock too. The evidence record has the wait, the load and the peers.
# With more than one job, a step gate that has a command of an exclusive level stops the run before dispatch (exit 11).
# -Check LEVEL prints the duration of each command and the load average.
# Exit codes: 0 all done, 3 already running, 10 stopped early, 11 blocked (also an amended or held step),
#             12 waiting for operator, 13 a checkpoint, acceptance or -Check failed, 75 usage limit (handoff).
#Requires -Version 7.0
[CmdletBinding()]
param(
    [string]$Repo = '.',
    [string]$Plan = '',
    [string]$Agent = $(if ($env:RALPH_AGENT) { $env:RALPH_AGENT } else { 'claude' }),
    [int]$Jobs = 0,
    [ValidateSet('wait', 'handoff')][string]$OnLimit = 'wait',
    [int]$MaxIterations = 1000,
    [switch]$Status, [switch]$Pause, [switch]$Resume, [switch]$Capabilities,
    [string]$Reconcile = '', [string]$PlanHead = '', [string]$Reason = '', [switch]$VerifyOnly,
    [string]$ReconcileStatus = '', [switch]$Evidence, [string]$Check = '',
    [string]$Peers = '',    # internal: the other steps of the batch, separated by commas
    [string]$Worker = '',   # internal: run one step in this process
    [string]$Checked = ''   # internal: the plan commit that passed the preflight
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if ($Capabilities) {
    'step-agent', 'operator-step', 'script-step', 'local-agent', 'gate-from-plan-branch', 'touches-enforced', 'early-stop', 'evidence-records', 'test-levels', 'checkpoints', 'exclusive-checks' | ForEach-Object { Write-Output $_ }
    exit 0
}
if ($Check -and $Check -notin 'regression', 'full') { [Console]::Error.WriteLine('ralph-looper: -Check needs regression or full'); exit 2 }
if (-not $Plan) { Write-Error 'ralph-looper: -Plan is required'; exit 2 }
if ($VerifyOnly -and -not $Reconcile) { [Console]::Error.WriteLine('ralph-looper: -VerifyOnly needs -Reconcile'); exit 2 }
if ($Agent -notin 'claude', 'codex', 'copilot', 'local') { Write-Error "ralph-looper: unknown -Agent '$Agent'"; exit 2 }

$Here = Split-Path -Parent $PSCommandPath
$Pick = Join-Path $Here 'lib/pick_step.py'
$Usage = Join-Path $Here 'lib/usage.py'
$Retry = Join-Path $Here 'lib/retry.py'
$EvidencePy = Join-Path $Here 'lib/evidence.py'
$Py = (Get-Command python -ErrorAction SilentlyContinue) ?? (Get-Command python3 -ErrorAction SilentlyContinue)
if (-not $Py) { Write-Error 'ralph-looper: python not found on PATH'; exit 2 }
$Py = $Py.Source

$RepoRoot = (& git -C $Repo rev-parse --show-toplevel).Trim()
if ($LASTEXITCODE -ne 0) { exit 2 }
$RepoName = Split-Path -Leaf $RepoRoot
$Base = if ($env:RALPH_WORK) { $env:RALPH_WORK } else { Join-Path $HOME 'repo-work' }
$Work = Join-Path (Join-Path $Base $RepoName) $Plan
$WT = Join-Path $Work 'worktrees'
$PWT = Join-Path $WT '_plan'
$Branch = "plan/$Plan"
$Ledger = Join-Path $Work 'ledger.jsonl'
foreach ($d in 'logs', 'results', 'attempts', 'worktrees', 'base', 'spec') { New-Item -ItemType Directory -Force -Path (Join-Path $Work $d) | Out-Null }

function Say([string]$m) { $line = "ralph-looper: $m"; Write-Host $line; Add-Content -Path (Join-Path $Work 'driver.out') -Value $line }
function Say-Block([string]$text) { foreach ($l in ($text -split "`r?`n")) { Write-Host $l; Add-Content -Path (Join-Path $Work 'driver.out') -Value $l } }

function Invoke-Pick { & $Py -I $Pick @args }
function Get-Field([string]$file, [string]$key) { $r = Invoke-Pick field $file $key; if ($null -eq $r) { '' } else { ($r -join "`n").Trim() } }

if ($Pause) { New-Item -ItemType File -Force -Path (Join-Path $Work 'PAUSE') | Out-Null; Write-Host 'paused'; exit 0 }
if ($Resume) { Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $Work 'PAUSE'); Write-Host 'resumed'; exit 0 }

# ---- plan branch and its worktree ----
git -C $RepoRoot worktree prune
git -C $RepoRoot rev-parse -q --verify "refs/heads/$Branch" *> $null
if ($LASTEXITCODE -ne 0) { git -C $RepoRoot branch $Branch HEAD; if ($LASTEXITCODE -ne 0) { exit 2 } }
if (-not (Test-Path $PWT)) { git -C $RepoRoot worktree add -q $PWT $Branch; if ($LASTEXITCODE -ne 0) { exit 2 } }
$PlanDir = Join-Path (Join-Path $PWT 'plans') $Plan
if (-not (Test-Path (Join-Path $PlanDir 'steps'))) { Write-Error "ralph-looper: no $PlanDir/steps on branch $Branch"; exit 2 }

function Get-Cfg([string]$key, [string]$default) {
    $f = Join-Path $PlanDir 'loop.yaml'
    if (Test-Path $f) {
        $m = Select-String -Path $f -Pattern "^$([regex]::Escape($key)):\s*(.*)$" | Select-Object -First 1
        if ($m) { $v = ($m.Matches[0].Groups[1].Value -replace '\s+#.*$', '').Trim().Trim('"'); if ($v) { return $v } }
    }
    return $default
}

if ($Status) {
    Invoke-Pick summary $PlanDir
    Write-Host "work dir: $Work"
    foreach ($w in @(Invoke-Pick waiting $PlanDir)) { if ($w) { Write-Host "waiting for operator: $w (see plans/$Plan/steps/$w.md)" } }
    if (Test-Path (Join-Path $Work 'PAUSE')) { Write-Host 'PAUSED' }
    if (Test-Path $Ledger) { Get-Content $Ledger -Tail 3 | ForEach-Object { $_.Substring(0, [Math]::Min(300, $_.Length)) } }
    exit 0
}

if ($Evidence) {   # read-only: no worker, no gate
    & $Py -I $EvidencePy status $PWT $Plan $Work
    exit $LASTEXITCODE
}

if ($ReconcileStatus) {
    & $Py -I (Join-Path $Here 'lib/resume_step.py') --inspect $RepoRoot $Plan $Work $ReconcileStatus
    exit $LASTEXITCODE
}

$StepTimeoutMin = [double](Get-Cfg 'step_timeout_minutes' '45')
$GateTimeoutMin = [double](Get-Cfg 'gate_timeout_minutes' '15')
$RegressionEvery = Get-Cfg 'regression_every' '0'
$MaxAttempts = [int](Get-Cfg 'max_attempts' '3')
$MaxUsd = [double](Get-Cfg 'max_usd' '0')
$MaxStepUsd = Get-Cfg 'max_step_usd' '6'
$GateShell = Get-Cfg 'gate_shell' 'pwsh'
if ($Jobs -le 0) { $Jobs = [int](Get-Cfg 'jobs' '1') }
$env:RALPH_AGENT = $Agent
foreach ($v in 'GH_TOKEN', 'GITHUB_TOKEN', 'GITLAB_TOKEN') { Remove-Item "Env:$v" -ErrorAction SilentlyContinue }
$env:GIT_TERMINAL_PROMPT = '0'

# ---- agent command lines (an executable and an argument list) ----
function Get-ClaudeArgs([string]$model) {
    $allow = 'Read,Edit,Write,Glob,Grep,Bash(git:*),Bash(python:*),Bash(python3:*),Bash(pwsh:*),Bash(bash:*),Bash(ls:*),Bash(cat:*),Bash(grep:*),Bash(find:*),Bash(mkdir:*),Bash(cp:*),Bash(mv:*),Bash(rm:*),Bash(echo:*),Bash(test:*),Bash(pwd:*),Bash(cd:*)'
    $a = @('-p', '--output-format', 'json')
    if ($model) { $a += @('--model', $model) }
    $a += @('--max-budget-usd', $MaxStepUsd, '--permission-mode', 'dontAsk', '--allowedTools', $allow,
        '--disallowedTools', 'Bash(git push:*)', 'Bash(gh:*)', 'Bash(curl:*)', 'Bash(wget:*)', 'Bash(ssh:*)')
    return $a
}

# An override command for an executor: AGENT_CMD_<NAME>, then AGENT_CMD for the -Agent executor.
# AGENT_CMD stays in the environment: the worker processes read it too.
function Get-Override([string]$name) {
    $v = [Environment]::GetEnvironmentVariable('AGENT_CMD_' + ($name.ToUpperInvariant() -replace '[^A-Z0-9]', '_'))
    if ($v) { return $v }
    if ($name -eq $Agent -and $env:AGENT_CMD) { return $env:AGENT_CMD }
    return ''
}
function Test-AgentKnown([string]$name) { $name -in 'claude', 'codex', 'copilot', 'local', 'script', 'operator' }
function Test-CanRun([string]$name) {
    if (-not (Test-AgentKnown $name)) { return $false }
    if (Get-Override $name) { return $true }
    switch ($name) {
        { $_ -in 'script', 'operator' } { return $true }
        'local' { return [bool]($env:LOCAL_AGENT_CMD -or (Get-Command local-coder-agent -ErrorAction SilentlyContinue)) }
        default { return [bool](Get-Command $name -ErrorAction SilentlyContinue) }
    }
}

function Get-AgentSpec([string]$agent, [string]$model, [string]$effort, [string]$prompt) {
    switch ($agent) {
        'claude' { return @{ Exe = 'claude'; Args = (Get-ClaudeArgs $model); Stdin = $true } }
        'local' {
            if ($env:LOCAL_AGENT_CMD) {
                $parts = @($env:LOCAL_AGENT_CMD -split '\s+' | Where-Object { $_ })
                return @{ Exe = $parts[0]; Args = @(@($parts | Select-Object -Skip 1) + (Get-ClaudeArgs $model)); Stdin = $true }
            }
            if (Get-Command local-coder-agent -ErrorAction SilentlyContinue) {
                return @{ Exe = 'local-coder-agent'; Args = (Get-ClaudeArgs $model); Stdin = $true }
            }
            throw "ralph-looper: the 'local' agent needs LOCAL_AGENT_CMD or 'local-coder-agent' on PATH"
        }
        'copilot' {
            $a = @('--no-auto-update', '--no-ask-user', '--assisted-approval', '--disable-builtin-mcps', '--output-format', 'json')
            if ($model) { $a += @('--model', $model) }
            if ($effort) { $a += @('--reasoning-effort', $effort) }
            $a += @('--allow-tool=shell(python)', '--allow-tool=shell(git)', '--allow-tool=shell(pwsh)', '--allow-tool=write',
                '--deny-tool=shell(git push)', '--deny-tool=shell(gh)', '--deny-tool=shell(curl)', '--deny-tool=shell(wget)', '--deny-tool=shell(ssh)',
                '--prompt', $prompt)
            return @{ Exe = 'copilot'; Args = $a; Stdin = $false }
        }
        'codex' {
            $a = @('exec')
            if ($model) { $a += @('-m', $model) }
            if ($effort) { $a += @('-c', "model_reasoning_effort=`"$effort`"") }
            $a += @('--approve-for-me', '--color', 'never', '--json', '-')
            return @{ Exe = 'codex'; Args = $a; Stdin = $true }
        }
        default { throw "ralph-looper: agent '$agent' has no command" }
    }
}

# ---- run a process with stdin text, output files and a timeout. Returns the exit code (124 = timeout). ----
$script:TimedOut = $false   # set by Invoke-Timed: did the last process reach its timeout?
function Invoke-Timed([string]$exe, [string[]]$argList, [string]$cwd, [string]$stdin, [string]$outFile, [string]$errFile, [double]$timeoutMin) {
    $psi = [System.Diagnostics.ProcessStartInfo]::new()
    $cmd = Get-Command $exe -ErrorAction SilentlyContinue
    $psi.FileName = if ($cmd) { $cmd.Source } else { $exe }
    foreach ($x in $argList) { $psi.ArgumentList.Add($x) }
    $psi.WorkingDirectory = $cwd
    $psi.RedirectStandardInput = $true; $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
    $psi.UseShellExecute = $false
    $p = [System.Diagnostics.Process]::Start($psi)
    $o = $p.StandardOutput.ReadToEndAsync(); $e = $p.StandardError.ReadToEndAsync()
    if ($stdin) { $p.StandardInput.Write($stdin) }
    $p.StandardInput.Close()
    $rc = 0
    $script:TimedOut = $false
    if (-not $p.WaitForExit([int]($timeoutMin * 60000))) { $p.Kill($true); $p.WaitForExit(); $rc = 124; $script:TimedOut = $true } else { $rc = $p.ExitCode }
    [System.IO.File]::WriteAllText($outFile, $o.GetAwaiter().GetResult())
    [System.IO.File]::WriteAllText($errFile, $e.GetAwaiter().GetResult())
    return $rc
}

# ---- an exclusive file lock. The OS frees it if the process dies. ----
function Lock-File([string]$path, [int]$waitSeconds) {
    $deadline = (Get-Date).AddSeconds($waitSeconds)
    while ($true) {
        try { return [System.IO.File]::Open($path, 'OpenOrCreate', 'ReadWrite', 'None') }
        catch [System.IO.IOException] { if ((Get-Date) -gt $deadline) { return $null }; Start-Sleep -Milliseconds 200 }
    }
}
function With-Lock([string]$path, [scriptblock]$body) {
    $fs = Lock-File $path 600
    if (-not $fs) { throw "could not get lock $path" }
    try { & $body } finally { $fs.Dispose() }
}

function Get-StepFile([string]$root, [string]$sid) { Join-Path $root "plans/$Plan/steps/$sid.md" }
function Get-Spent { $t = 0.0; if (Test-Path $Ledger) { foreach ($l in Get-Content $Ledger) { if ($l.Trim()) { $r = $l | ConvertFrom-Json; if ($r.PSObject.Properties['cost_usd'] -and $r.cost_usd) { $t += [double]$r.cost_usd } } } }; $t.ToString('F4', [cultureinfo]::InvariantCulture) }
function Read-Attempts([string]$sid) { $f = Join-Path $Work "attempts/$sid"; if (Test-Path $f) { [int](Get-Content $f -Raw) } else { 0 } }

# ---- helpers for one step ----
function Get-StepRel([string]$sid) { "plans/$Plan/steps/$sid.md" }

# Run a gate or a `run:` command with the gate shell. Returns the exit code (124 = timeout).
function Invoke-Shell([string]$command, [string]$cwd, [string]$outFile, [double]$timeoutMin) {
    $gargs = if ($GateShell -eq 'bash') { @('bash', '-c', $command) } else { @('pwsh', '-NoProfile', '-Command', $command) }
    return Invoke-Timed $gargs[0] $gargs[1..($gargs.Count - 1)] $cwd '' $outFile "$outFile.err" $timeoutMin
}

# Save the step file of commit $startRev to $spec. Returns $true on success.
function Save-Spec([string]$startRev, [string]$rel, [string]$spec) {
    if (-not $startRev) { return $false }
    $text = & git -C $RepoRoot show "${startRev}:$rel" 2>$null
    if ($LASTEXITCODE -ne 0) { return $false }
    Set-Content -Path $spec -Value $text
    return $true
}

function Merge-Step([string]$sid, [string]$br) {
    $state = @{ merged = $false }
    With-Lock (Join-Path $Work 'merge.lock') {
        git -C $PWT merge --no-ff -q -m "plan($Plan): merge $sid" $br 2>> (Join-Path $Work 'logs/merge.err') | Out-Null
        if ($LASTEXITCODE -eq 0) { $state.merged = $true } else { git -C $PWT merge --abort 2>$null | Out-Null }
    } | Out-Null
    return $state.merged
}

function Remove-StepWorktree([string]$sid) {
    git -C $RepoRoot worktree remove --force (Join-Path $WT $sid) 2>$null
    git -C $RepoRoot branch -q -D "step/$Plan/$sid" 2>$null
    Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $Work "base/$sid")
}

# ---- attempt records. $a holds the facts of one attempt. A fact that is $null stays unknown. ----
function New-Attempt([string]$sid, [string]$route, [int]$attempts) {
    return @{ Sid = $sid; Route = $route; Number = $attempts + 1; Id = ''; Launched = $false; Clock = [System.Diagnostics.Stopwatch]::StartNew()
        WorkerExit = $null; WorkerTimeout = $false; Gate = 'none'; GateExit = $null; GateTimeout = $false; ChangedKeys = ''; MergedHead = ''
        GateMs = $null; GateTree = ''; GateTreeAfter = ''; EvidenceNote = '' }
}
# Write the start record. Call it just before a worker starts.
function Write-Start([hashtable]$a) {
    $a.Launched = $true
    $a.Id = "$(& $Py -I $Usage --record start --ledger $Ledger --step $a.Sid --route $a.Route --attempt $a.Number 2>$null)".Trim()
}
function Write-Outcome([hashtable]$a, [string]$stage, [string]$disposition, [string]$reason = '') {
    $list = @('--record', 'outcome', '--ledger', $Ledger, '--step', $a.Sid, '--route', $a.Route, '--attempt', $a.Number,
        '--launched', "$($a.Launched)".ToLowerInvariant(), '--stage', $stage, '--disposition', $disposition, '--gate', $a.Gate,
        '--elapsed', [int][Math]::Floor($a.Clock.Elapsed.TotalSeconds))
    if ($a.Id) { $list += @('--attempt-id', $a.Id) }
    if ($null -ne $a.WorkerExit) { $list += @('--worker-exit', $a.WorkerExit, '--worker-timeout', "$($a.WorkerTimeout)".ToLowerInvariant()) }
    if ($null -ne $a.GateExit) { $list += @('--gate-exit', $a.GateExit, '--gate-timeout', "$($a.GateTimeout)".ToLowerInvariant()) }
    if ($null -ne $a.GateMs) { $list += @('--gate-ms', $a.GateMs) }
    if ($a.ChangedKeys) { $list += @('--changed-keys', $a.ChangedKeys) }
    if ($a.MergedHead) { $list += @('--merged-head', $a.MergedHead) }
    if ($reason) { $list += @('--reason', $reason) }
    & $Py -I $Usage @list *> $null
}
# Run the gate in $cwd. Sets Gate, GateExit and GateTimeout. Returns $true if it passed.
function Test-Gate([hashtable]$a, [string]$gate, [string]$cwd) {
    $a.Gate = 'fail'
    if (-not $gate) { return $false }
    $log = Join-Path $Work "logs/gate-$($a.Sid).out"
    $a.GateTree = "$(& $Py -I $EvidencePy tree $cwd 2>$null)".Trim()   # the tree that the gate checks
    $clock = [System.Diagnostics.Stopwatch]::StartNew()
    $a.GateExit = Invoke-Shell $gate $cwd $log $GateTimeoutMin
    $a.GateMs = [int64][Math]::Floor($clock.Elapsed.TotalMilliseconds)
    $a.GateTreeAfter = "$(& $Py -I $EvidencePy tree $cwd 2>$null)".Trim()
    $a.GateTimeout = $script:TimedOut
    # As the bash driver does, keep all gate output in the log that the failure message names.
    [System.IO.File]::AppendAllText($log, [System.IO.File]::ReadAllText("$log.err"))
    Remove-Item -Force "$log.err"
    if ($a.GateExit -ne 0) { return $false }
    $a.Gate = 'pass'
    return $true
}
# Write the evidence record of the gate that just ran (lib/usage.py). Sets EvidenceNote: empty if the record is exact.
function Write-GateEvidence([hashtable]$a, [string]$result, [string]$gate, [string]$cwd, [string]$startRev, [string]$rel, [string]$committedTree = '') {
    $a.EvidenceNote = ''
    if (-not $a.GateTree) { return }   # the gate did not run
    $peerList = @($Peers -split ',' | Where-Object { $_ -and $_ -ne $a.Sid }) -join ','
    $list = @('--record-evidence', '--record-gate', $result, '--work', $Work, '--plan', $Plan, '--step', $a.Sid, '--route', $a.Route,
        '--attempt', $a.Number, '--tree', $a.GateTree, '--gate-text', $gate, '--cwd', $cwd, '--spec-commit', $startRev, '--step-file', $rel)
    # An empty value is left out: older PowerShell 7 builds drop an empty argument.
    if ($a.GateTreeAfter) { $list += @('--tree-after', $a.GateTreeAfter) }
    if ($peerList) { $list += @('--peers', $peerList) }
    if ($committedTree) { $list += @('--committed-tree', $committedTree) }
    if ($a.Id) { $list += @('--attempt-id', $a.Id) }
    if ($null -ne $a.GateExit) { $list += @('--gate-exit', $a.GateExit, '--gate-timeout', "$($a.GateTimeout)".ToLowerInvariant()) }
    if ($null -ne $a.GateMs) { $list += @('--gate-ms', $a.GateMs) }
    $out = "$(& $Py -I $Usage @list 2>> (Join-Path $Work 'logs/evidence.err'))".Trim()
    if ($out -like 'inexact*') { $a.EvidenceNote = $out.Substring(7).Trim() }
}
# After the gate and the scope check: run the level that the step owes (lib/usage.py --escalate). Returns a hashtable
# with Ok (exit 0: nothing owed or the level passed) and Message (the one line that the tool prints).
function Invoke-Escalation([hashtable]$a, [string]$cwd, [string]$startRev, [string]$rel, [string]$testLevel) {
    $peerList = @($Peers -split ',' | Where-Object { $_ -and $_ -ne $a.Sid }) -join ','
    $list = @('--repo', $RepoRoot, '--commit', $startRev, '--work', $Work, '--plan', $Plan, '--step', $a.Sid, '--route', $a.Route,
        '--attempt', $a.Number, '--cwd', $cwd, '--step-file', $rel, '--shell', $(if ($GateShell -eq 'bash') { 'bash' } else { 'pwsh' }),
        '--default-timeout', $GateTimeoutMin.ToString([cultureinfo]::InvariantCulture))
    # An empty value is left out: older PowerShell 7 builds drop an empty argument.
    if ($peerList) { $list += @('--peers', $peerList) }
    if ($a.Id) { $list += @('--attempt-id', $a.Id) }
    if ($testLevel) { $list += @('--test-level', $testLevel) }
    # lib/checkpoint.py escalate runs lib/usage.py --escalate. An exclusive owed level waits for the batch peers, then for the host lock.
    $msg = "$(& $Py -I (Join-Path $Here 'lib/checkpoint.py') escalate --batch-dir (Join-Path $Work 'batch') --self $a.Sid -- --escalate @list 2>> (Join-Path $Work 'logs/evidence.err'))".Trim()
    $rc = $LASTEXITCODE
    if ($rc -ne 0 -and -not $msg) { $msg = "escalation check FAILED (exit $rc; see logs/evidence.err)" }
    return @{ Ok = ($rc -eq 0); Message = $msg }
}
function Get-GateSuffix([hashtable]$a) { if ($a.EvidenceNote) { " EVIDENCE NOT EXACT: $($a.EvidenceNote)" } else { '' } }

# After Merge-Step. Record a merge only if Git shows new work on the plan branch.
function Write-Merge([hashtable]$a, [string]$head, [string]$startRev) {
    $confirmed = $false
    if ($head -and $head -ne $startRev) {
        git -C $RepoRoot merge-base --is-ancestor $head "refs/heads/$Branch" 2>$null
        $confirmed = ($LASTEXITCODE -eq 0)
    }
    if ($confirmed) { $a.MergedHead = $head; Write-Outcome $a 'merge' 'merged' } else { Write-Outcome $a 'merge' 'unconfirmed' }
}

function Write-ScriptLedger([string]$sid, [int]$rc, [int]$secs, [string]$tier, [int]$attempt, [string]$attemptId) {
    $rec = [ordered]@{ ts = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ'); step = $sid; agent = 'script'; route = 'script'; attempt = $attempt; gate = 'none'
        exit_code = $rc; seconds = $secs; tier = $tier; model_requested = ''; effort_requested = ''
        cost_usd = 0.0; cost_est_usd = 0.0; ai_credits = 0; tok_fresh_in = 0; tok_cache_read = 0
        tok_cache_write = 0; tok_out = 0; tok_reasoning = 0; api_calls = 0; model_reported = ''
        models_all = @(); model_mismatch = $false; usage_limited = $false }
    if ($attemptId) { $rec.attempt_id = $attemptId }
    Add-Content -Path $Ledger -Value ($rec | ConvertTo-Json -Compress)
}

# Apply a saved decision "VERDICT REASON ATTEMPT" of lib/retry.py. It sets the attempt count, blocks the step
# after a stop or after MaxAttempts, and keeps the failed attempt for the next decision. Safe to run again after a kill.
function Complete-Failure([string]$sid, [string]$line, [System.Collections.Generic.List[string]]$buf) {
    $verdict, $reason, $n = $line -split ' '
    $n = [int]$n
    Set-Content (Join-Path $Work "attempts/$sid") $n; Set-Content (Join-Path $Work "results/$sid") 'fail'
    $why = ''
    if ($verdict -eq 'stop') { $why = $reason } elseif ($n -ge $MaxAttempts) { $why = "after $MaxAttempts attempts" }
    if ($why) {
        $rel = Get-StepRel $sid
        Invoke-Pick set (Join-Path $PWT $rel) status blocked
        With-Lock (Join-Path $Work 'merge.lock') { git -C $PWT add -- $rel; git -C $PWT commit -q -m "plan($Plan): $sid blocked: $why" } | Out-Null
        $buf.Add("result: $sid marked blocked")
        if ($verdict -eq 'stop') { $buf.Add("NEEDS ORCHESTRATOR: ${sid}: $reason (see Resume notes and logs/gate-$sid.out)") }
    }
    & $Py -I $Retry settle $Work $sid | Out-Null
}

# Write the outcome record of a failed attempt and decide if a retry can help (lib/retry.py). The decision is saved
# before it is applied, so a kill does not lose it. It reads the variables of Invoke-Step.
function Register-Failure([string]$stage, [string]$message) {
    if ($VerifyOnly) {   # no worker ran: no attempt, and the step stays open
        Write-Outcome $a $stage 'failed'
        Set-Content (Join-Path $Work "results/$sid") 'fail'
        $buf.Add("result: $message (verify only: no attempt used)")
        return
    }
    $ra = @('failed', $Work, $sid, '--attempt', ($attempts + 1), '--timeout', "$($a.WorkerTimeout)".ToLowerInvariant(), '--route', $exe, '--base', $startRev)
    # An empty value is left out: older PowerShell 7 builds drop an empty argument.
    if ($treeBefore) { $ra += @('--tree-before', $treeBefore) }
    if ($treeAfter) { $ra += @('--tree-after', $treeAfter) }
    if ($exe -ne 'script') { $ra += @('--output', $out) }
    $line = "$(& $Py -I $Retry @ra 2>$null)".Trim()
    if ($LASTEXITCODE -ne 0 -or -not $line) { $line = "retry - $($attempts + 1)" }
    $verdict, $reason, $number = $line -split ' '
    if ($verdict -eq 'stop') { Write-Outcome $a $stage 'escalated' $reason } else { Write-Outcome $a $stage 'failed' }
    $buf.Add("result: $message")
    Complete-Failure $sid $line $buf
}

# ---- operator step: no agent. Run the gate in a fresh worktree. A failed gate is not an attempt. ----
function Invoke-Operator([string]$sid) {
    $swt = Join-Path $WT $sid; $br = "step/$Plan/$sid"; $rel = Get-StepRel $sid
    $res = Join-Path $Work "results/$sid"; $spec = Join-Path $Work "spec/$sid.md"
    $a = New-Attempt $sid 'operator' (Read-Attempts $sid)
    if (Test-Path $swt) { Remove-StepWorktree $sid }
    $startRev = if ($Checked) { $Checked } else { (git -C $RepoRoot rev-parse $Branch).Trim() }
    if (-not (Save-Spec $startRev $rel $spec)) { Write-Outcome $a 'setup' 'failed'; Set-Content $res 'fail'; "result: $sid has no step file on $Branch"; return }
    $gate = Get-Field $spec 'gate'
    git -C $RepoRoot worktree add -q -B $br $swt $startRev
    if ($LASTEXITCODE -ne 0) { Write-Outcome $a 'setup' 'failed'; Set-Content $res 'fail'; return }
    Set-Content (Join-Path $Work "base/$sid") $startRev
    "checking operator step $sid"
    if (Test-Gate $a $gate $swt) {
        $sfile = Join-Path $swt $rel
        Invoke-Pick set $sfile status done
        Invoke-Pick set $sfile claimed_by operator
        Invoke-Pick set $sfile claimed_at (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
        $atTree = if ($a.GateTree) { " at tree $($a.GateTree.Substring(0, 12))" } else { '' }
        Invoke-Pick set $sfile evidence "gate passed $((Get-Date).ToUniversalTime().ToString('yyyy-MM-dd'))$atTree (operator step, driver-verified)"
        git -C $swt add -- $rel; git -C $swt commit -q -m "plan($Plan): $sid done (operator)"
        $head = "$(git -C $swt rev-parse HEAD)".Trim()
        Write-GateEvidence $a 'pass' $gate $swt $startRev $rel "$(git -C $swt rev-parse 'HEAD^{tree}')".Trim()
        if (Merge-Step $sid $br) {
            Write-Merge $a $head $startRev
            Remove-StepWorktree $sid; Set-Content $res 'done'
            "result: $sid done (operator gate passed, merged into $Branch)$(Get-GateSuffix $a)"
        } else {
            Write-Outcome $a 'merge' 'failed'
            Remove-StepWorktree $sid; Set-Content $res 'wait'
            "result: $sid MERGE CONFLICT (see logs/merge.err)"
        }
    } else {
        Write-GateEvidence $a 'fail' $gate $swt $startRev $rel
        Write-Outcome $a 'operator' 'wait'
        Remove-StepWorktree $sid; Set-Content $res 'wait'
        "waiting for operator: $sid (see plans/$Plan/steps/$sid.md)"
    }
}

# ---- run one step ----
function Invoke-Step([string]$sid) {
    $swt = Join-Path $WT $sid
    $br = "step/$Plan/$sid"
    $rel = Get-StepRel $sid
    $spec = Join-Path $Work "spec/$sid.md"
    $buf = [System.Collections.Generic.List[string]]::new()
    $res = Join-Path $Work "results/$sid"
    $attempts = Read-Attempts $sid
    # The driver-owned keys come from the plan commit from which the step worktree started.
    if (Test-Path $swt) {
        $bf = Join-Path $Work "base/$sid"
        $startRev = if (Test-Path $bf) { (Get-Content $bf -Raw).Trim() } else { '' }
        if (-not $startRev) { $startRev = "$(git -C $RepoRoot merge-base $br $Branch 2>$null)".Trim() }
    } else { $startRev = if ($Checked) { $Checked } else { (git -C $RepoRoot rev-parse $Branch).Trim() } }
    $a = New-Attempt $sid $Agent $attempts
    $treeBefore = ''; $treeAfter = ''; $out = ''
    if (-not (Save-Spec $startRev $rel $spec)) { Write-Outcome $a 'setup' 'failed'; Set-Content $res 'fail'; "result: $sid has no step file at the plan commit $startRev"; return }
    if ($VerifyOnly) {   # reconciled work: the checks only, no worker
        $exe = 'reconcile'; $model = 'no-worker'; $rc = 'none'; $a.Route = $exe
        $sfile = Join-Path $swt $rel
        $buf.Add("verifying step $sid (reconciled work, no worker)")
        Invoke-Verify; return
    }
    # A decision that an earlier run saved and did not apply (a kill between the failed attempt and its end).
    $pend = "$(& $Py -I $Retry pending $Work $sid 2>$null)".Trim()
    if ($LASTEXITCODE -eq 0 -and $pend) {
        if (Test-Path $swt) {
            $buf.Add("recovering the decision of step ${sid}: $pend")
            $pv, $pr, $pn = $pend -split ' '
            Complete-Failure $sid $pend $buf
            if ($pv -eq 'stop' -or [int]$pn -ge $MaxAttempts) { $buf -join "`n"; return }
            $attempts = [int]$pn; $a.Number = $attempts + 1
        } else { Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $Work "retry/$sid.pending") }
    }
    $fmAgent = Get-Field $spec 'agent'; $fallback = Get-Field $spec 'fallback'
    $exe = if ($fmAgent) { $fmAgent } else { $Agent }
    if ($fallback -and ($attempts -ge 1 -or -not (Test-CanRun $exe))) { $exe = $fallback }
    $a.Route = $exe
    if (-not (Test-CanRun $exe)) { Write-Outcome $a 'route' 'unavailable'; Set-Content $res 'unavailable'; "waiting: agent $exe not available (step $sid not started)"; return }
    if ($exe -eq 'operator') { Invoke-Operator $sid; return }

    if (-not (Test-Path $swt)) {
        git -C $RepoRoot worktree add -q -B $br $swt $startRev
        if ($LASTEXITCODE -ne 0) { Write-Outcome $a 'setup' 'failed'; Set-Content $res 'fail'; return }
        Set-Content (Join-Path $Work "base/$sid") $startRev
        $buf.Add("starting step $sid (new worktree)")
    } else { $buf.Add("resuming step $sid (worktree exists: previous run stopped)") }
    $sfile = Join-Path $swt $rel
    $tier = Get-Field $spec 'tier'; if (-not $tier) { $tier = 'standard' }
    if ($attempts -ge 1) { $tier = 'standard' }
    $model = ''; $effort = ''
    if ($exe -ne 'script') { $model = Get-Cfg "${exe}_model_$tier" ''; $effort = Get-Cfg "${exe}_effort_$tier" '' }
    $env:RALPH_STEP = $sid; $env:RALPH_PLAN = $Plan; $env:RALPH_MODEL = $model; $env:RALPH_EFFORT = $effort; $env:RALPH_TIER = $tier
    $env:RALPH_STEP_AGENT = $exe
    $buf.Add("step=$sid agent=$exe tier=$tier model=$(if ($model) { $model } else { 'cli-default' }) effort=$(if ($effort) { $effort } else { 'default' }) attempts=$attempts")

    $stamp = Get-Date -Format 'yyyyMMddTHHmmss'
    $out = Join-Path $Work "logs/$sid-$stamp.json"
    $headBefore = (git -C $swt rev-parse HEAD).Trim()
    $treeBefore = "$(& $Py -I $EvidencePy tree $swt 2>$null)".Trim()
    $t0 = Get-Date
    if ($exe -eq 'script') {
        # ---- script step: a deterministic command. No model call. ----
        $runCmd = Get-Field $spec 'run'
        Write-Start $a
        if ($runCmd) { $rc = Invoke-Shell $runCmd $swt $out $StepTimeoutMin; $a.WorkerTimeout = $script:TimedOut }
        else { Set-Content "$out.err" 'script step has no run: command'; $rc = 2 }
        $a.WorkerExit = $rc
        $treeAfter = "$(& $Py -I $EvidencePy tree $swt 2>$null)".Trim()
        $secs = [int]((Get-Date) - $t0).TotalSeconds
        Write-ScriptLedger $sid $rc $secs $tier ($attempts + 1) $a.Id
        $buf.Add("--- usage: step=$sid agent=script ---"); $buf.Add("time: ${secs}s  exit_code: $rc"); $buf.Add('cost: usd=0 (no model)')
    } else {
        $promptText = (Get-Content (Join-Path $Here 'lib/PROMPT.md') -Raw).Replace('{{PLAN}}', $Plan).Replace('{{STEP}}', $sid)
        Set-Content -Path (Join-Path $Work "logs/prompt-$sid.md") -Value $promptText
        $override = Get-Override $exe
        Write-Start $a
        if ($override) { $rc = Invoke-Timed 'pwsh' @('-NoProfile', '-Command', $override) $swt $promptText $out "$out.err" $StepTimeoutMin }
        else {
            $spec2 = Get-AgentSpec $exe $model $effort $promptText
            $rc = Invoke-Timed $spec2.Exe $spec2.Args $swt $(if ($spec2.Stdin) { $promptText } else { '' }) $out "$out.err" $StepTimeoutMin
        }
        $a.WorkerExit = $rc; $a.WorkerTimeout = $script:TimedOut
        $treeAfter = "$(& $Py -I $EvidencePy tree $swt 2>$null)".Trim()
        $secs = [int]((Get-Date) - $t0).TotalSeconds
        $ublock = & $Py -I $Usage --agent $exe --out $out --ledger $Ledger --rc $rc --seconds $secs --step $sid --tier $tier --model $model --effort $effort --route $exe --attempt ($attempts + 1) --head-before $headBefore --cwd $swt --attempt-id "$($a.Id)"
        $buf.Add(($ublock -join "`n"))
        if ($ublock -match '(?m)^outcome: limit') { Write-Outcome $a 'executor' 'limit'; Set-Content $res 'limit'; $buf -join "`n"; return }
    }

    Invoke-Verify
}

# ---- verify: the driver checks the scope and runs the gate itself. It does not trust the agent. ----
# Invoke-Verify reads the variables of Invoke-Step.
function Invoke-Verify {
    $changed = @(Invoke-Pick same $spec $sfile)
    if ($LASTEXITCODE -ne 0) {
        $a.ChangedKeys = @($changed | Where-Object { $_ }) -join ','
        Register-Failure 'contract' "$sid changed its own gate or scope (keys: $(($changed | Where-Object { $_ }) -join ', '))"
        $buf -join "`n"; return
    }
    $gate = Get-Field $spec 'gate'
    $gateOk = Test-Gate $a $gate $swt
    if (-not $gateOk) { Write-GateEvidence $a 'fail' $gate $swt $startRev $rel }
    if (-not $VerifyOnly) {
        $gl = @('--record-gate', $a.Gate, '--ledger', $Ledger, '--step', $sid, '--route', $exe, '--attempt', ($attempts + 1), '--attempt-id', "$($a.Id)")
        if ($null -ne $a.GateMs) { $gl += @('--gate-ms', $a.GateMs) }
        & $Py -I $Usage @gl *> $null
    }
    if (-not $gateOk) {
        $how = if ($a.GateTimeout) { 'timeout' } elseif ($null -ne $a.GateExit) { "exit $($a.GateExit)" } else { 'exit none' }
        Register-Failure 'gate' "$sid gate FAILED (gate $how, worker exit $rc, attempt $($attempts + 1)/$MaxAttempts; see logs/gate-$sid.out)"
        $buf -join "`n"; return
    }
    $scopeErr = Join-Path $Work "logs/scope-$sid.out"
    $allowed = @(& $Py -I $Pick scope $swt $startRev $spec $rel 2> $scopeErr)
    if ($LASTEXITCODE -ne 0) {
        Write-GateEvidence $a 'pass' $gate $swt $startRev $rel
        $bad = @(Get-Content $scopeErr | ForEach-Object { $_ -replace '^outside touches: ', '' }) -join ' '
        Register-Failure 'scope' "$sid changed files outside touches: $bad"
        $buf -join "`n"; return
    }
    # The level that the step owes (the declaration of the plan commit, never the step copy). See lib/levels.py.
    $esc = Invoke-Escalation $a $swt $startRev $rel (Get-Field $spec 'test_level')
    if (-not $esc.Ok) {
        Write-GateEvidence $a 'pass' $gate $swt $startRev $rel
        Register-Failure 'escalation' "$sid $($esc.Message)"
        $buf -join "`n"; return
    }
    if ($esc.Message) { $buf.Add("$sid $($esc.Message)") }
    Invoke-Pick set $sfile status done
    Invoke-Pick set $sfile claimed_by "$exe $(if ($model) { $model } else { 'cli-default' })"
    Invoke-Pick set $sfile claimed_at (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
    $atTree = if ($a.GateTree) { " at tree $($a.GateTree.Substring(0, 12))" } else { '' }
    Invoke-Pick set $sfile evidence "gate passed $((Get-Date).ToUniversalTime().ToString('yyyy-MM-dd'))$atTree (driver-verified)"
    $env:GIT_LITERAL_PATHSPECS = '1'
    git -C $swt add -A -- $rel @($allowed | Where-Object { $_ })
    Remove-Item Env:GIT_LITERAL_PATHSPECS
    # Secret guard: the commits the agent made and the staged files. A finding fails the attempt. Nothing is merged.
    $guardOut = Join-Path $Work "logs/secret-guard-$sid.out"
    $guard = Join-Path $Here 'scripts/secret_guard.py'
    $guardCopy = Join-Path $Work "spec/guard-$sid.py"
    $guardText = & git -C $RepoRoot show "${startRev}:scripts/secret_guard.py" 2>$null
    if ($LASTEXITCODE -eq 0) { Set-Content -Path $guardCopy -Value $guardText; $guard = $guardCopy }
    $env:SECRET_GUARD = Join-Path $Here 'scripts/secret_guard.py'
    & $Py -I $guard --root $swt --staged *> $guardOut
    $guardRc = $LASTEXITCODE
    if ($guardRc -eq 0) { & $Py -I $guard --root $swt --range "$startRev..HEAD" *>> $guardOut; $guardRc = $LASTEXITCODE }
    if ($guardRc -ne 0) {
        Write-GateEvidence $a 'pass' $gate $swt $startRev $rel
        git -C $swt reset -q --hard $startRev; git -C $swt clean -qfd
        Register-Failure 'secret-guard' "$sid secret guard FAILED (see logs/secret-guard-$sid.out)"
        $buf -join "`n"; return
    }
    git -C $swt commit -q -m "plan($Plan): $sid done"
    $head = "$(git -C $swt rev-parse HEAD)".Trim()
    Write-GateEvidence $a 'pass' $gate $swt $startRev $rel "$(git -C $swt rev-parse 'HEAD^{tree}')".Trim()
    if (Merge-Step $sid $br) {
        Write-Merge $a $head $startRev
        Remove-StepWorktree $sid
        Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $Work "attempts/$sid")
        & $Py -I $Retry forget $Work $sid | Out-Null
        Set-Content $res 'done'; $buf.Add("result: $sid done (gate passed, merged into $Branch)$(Get-GateSuffix $a)")
    } else {
        Write-Outcome $a 'merge' 'failed'
        if (-not $VerifyOnly) { Set-Content (Join-Path $Work "attempts/$sid") ($attempts + 1) }
        Set-Content $res 'fail'
        $buf.Add("result: $sid MERGE CONFLICT (see logs/merge.err); worktree kept")
    }
    $buf -join "`n"
}

if ($Worker) {
    try { Invoke-Step $Worker } finally {   # the marker tells the exclusive checks of the batch peers that this step ended
        $batchDir = Join-Path $Work 'batch'
        New-Item -ItemType Directory -Force $batchDir | Out-Null
        Set-Content -Path (Join-Path $batchDir "$Worker.done") -Value ''
    }
    exit 0
}

# ---- single instance: the lock handle is not inherited by child processes ----
$LockHandle = Lock-File (Join-Path $Work '.lock') 0
if (-not $LockHandle) { [Console]::Error.WriteLine("ralph-looper: another loop runs for $RepoName/$Plan (lock held)."); exit 3 }

# Invoke-Checkpoint MODE [ARGS...] : lib/checkpoint.py for the plan commit in $checkedRev. Output goes to the log and the
# console. Exit 0 = nothing due or passed, 13 = failed, other = error. The lock handle is not inherited.
function Invoke-Checkpoint([string]$mode, [string[]]$more = @()) {
    $lines = @(& $Py -I (Join-Path $Here 'lib/checkpoint.py') $mode $RepoRoot $Plan $Work $checkedRev '--shell' 'pwsh' `
        '--default-timeout' $GateTimeoutMin.ToString([cultureinfo]::InvariantCulture) @more)
    $code = $LASTEXITCODE
    if ($lines.Count -gt 0) { Say-Block ($lines -join "`n") }
    return $code
}

if ($Check) {   # run a level on the plan head now: no worker, no attempt
    $checkedRev = "$(git -C $RepoRoot rev-parse "refs/heads/$Branch")".Trim()
    $code = Invoke-Checkpoint 'check' @('--level', $Check)
    if ($code -ne 0 -and $code -ne 13) { $code = 11 }
    $LockHandle.Dispose()
    exit $code
}

# ---- reconcile one step with a committed amendment (the driver lock is held) ----
if ($Reconcile) {
    $lines = @(& $Py -I (Join-Path $Here 'lib/resume_step.py') --reconcile $RepoRoot $Plan $Work $Reconcile --plan-head $PlanHead --reason $Reason)
    $code = $LASTEXITCODE
    Say-Block ($lines -join "`n")
    if ($code -eq 4) { $code = 0 }
    elseif ($code -eq 0 -and -not $VerifyOnly) { Say "run the loop again to resume $Reconcile" }
    elseif ($code -eq 0) {
        $rf = Join-Path $Work "results/$Reconcile"
        Remove-Item -Force -ErrorAction SilentlyContinue $rf
        Say-Block (@(Invoke-Step $Reconcile) -join "`n")
        if (-not (Test-Path $rf) -or (Get-Content $rf -Raw).Trim() -ne 'done') { $code = 11 }
    }
    $LockHandle.Dispose()
    exit $code
}

Say "start: repo=$RepoName plan=$Plan agent=$Agent jobs=$Jobs work=$Work"
$iter = 0; $stall = 0; $result = 0
$skip = @(); $waitingOps = @()   # steps not to start again in this run: operator steps that wait, agents not available
$levelsSaid = $false
$notes = @(); $amended = @(); $said = @()   # retained steps that must not start (checked again in each batch)
$session = "$PID-$([DateTime]::UtcNow.Ticks)"   # a new process checks the plan again
while ($true) {
    if (Test-Path (Join-Path $Work 'PAUSE')) { Say 'PAUSE found. Run -Resume.'; $result = 10; break }
    if (Test-Path (Join-Path $Work 'STOP')) { Say 'STOP found.'; $result = 10; break }
    if ($iter -ge $MaxIterations) { Say 'iteration budget reached'; $result = 10; break }
    if ($MaxUsd -gt 0 -and [double](Get-Spent) -ge $MaxUsd) { Say "cost cap reached (`$$MaxUsd)"; $result = 10; break }

    # The checker of the target, from the plan commit, runs before any dispatch. See lib/target_preflight.py.
    $checkedRev = "$(git -C $RepoRoot rev-parse "refs/heads/$Branch")".Trim()
    $report = @(& $Py -I (Join-Path $Here 'lib/target_preflight.py') $RepoRoot $Plan $Work $checkedRev $session $GateTimeoutMin.ToString([cultureinfo]::InvariantCulture))
    $preflightRc = $LASTEXITCODE
    if ($report.Count -gt 0) { Say-Block ($report -join "`n") }
    if ($preflightRc -ne 0) { Say "PREFLIGHT FAILED: no worker started. Correct the plan or the checker on $Branch, then run again."; $result = 11; break }
    # The level declaration of the plan commit is checked before any dispatch. A missing file is a notice, one time for each run.
    $levelsOut = @(& $Py -I $Usage --levels-preflight --repo $RepoRoot --commit $checkedRev)
    $levelsRc = $LASTEXITCODE
    if ($levelsRc -eq 3) {
        if (-not $levelsSaid) { Say-Block ($levelsOut -join "`n"); $levelsSaid = $true }
    } elseif ($levelsRc -ne 0) {
        Say-Block ($levelsOut -join "`n")
        Say "LEVELS FAILED: no worker started. Correct test-levels.toml on $Branch, then run again."; $result = 11; break
    }
    # With more than one job a gate must not run a timed (exclusive) command: the host is not quiet. See lib/levels.py.
    if ($Jobs -gt 1) {
        $gatesOut = @(& $Py -I (Join-Path $Here 'lib/levels.py') exclusive-gates $RepoRoot $checkedRev $Plan)
        if ($LASTEXITCODE -ne 0) {
            Say-Block ($gatesOut -join "`n")
            Say "EXCLUSIVE COMMAND IN A GATE: no worker started. Move the command to a level of test-levels.toml on $Branch, then run again."; $result = 11; break
        }
    }
    # Between batches no worker runs: a regression checkpoint can run now (lib/checkpoint.py). A failure stops the run.
    $cpCode = Invoke-Checkpoint 'after-batch' @('--every', $RegressionEvery)
    if ($cpCode -eq 13) { Say 'CHECKPOINT: no worker started. The orchestrator must repair the plan head, then run again.'; $result = 13; break }
    elseif ($cpCode -ne 0) { Say "CHECKPOINT ERROR (exit $cpCode): no worker started."; $result = 11; break }
    $tree = Join-Path $Work 'preflight/tree'
    $pickDir = if (Test-Path $tree) { Join-Path $tree "plans/$Plan" } else { $PlanDir }

    # steps whose worktree exists and that are not done on the plan branch: resume first
    $retained = @()
    foreach ($d in Get-ChildItem -Directory $WT | Sort-Object Name) {
        if ($d.Name -eq '_plan') { continue }
        $st = Get-Field (Get-StepFile $PWT $d.Name) 'status'
        if ($st -eq 'done') { git -C $RepoRoot worktree remove --force $d.FullName; git -C $RepoRoot branch -q -D "step/$Plan/$($d.Name)" 2>$null; continue }
        if ($st -eq 'blocked') { continue }
        if ($d.Name -in $skip) { continue }
        $retained += $d.Name
    }
    # A retained step starts again only with an unchanged contract and if it is still eligible.
    # A step that does not start uses no slot and no attempt, and the picker must not select it.
    $active = @(); $notes = @(); $amended = @(); $passed = @()
    if ($retained.Count -gt 0) {
        $verdicts = @(& $Py -I (Join-Path $Here 'lib/resume_step.py') $RepoRoot $Plan $Work @retained)
        if ($LASTEXITCODE -ne 0) { Say 'cannot check the retained steps; no worker started'; $result = 11; break }
        foreach ($line in $verdicts) {
            if (-not $line) { continue }
            $verdict, $sid, $note = $line -split "`t", 3
            if ($verdict -eq 'resume') { $active += $sid; continue }
            $passed += $sid
            if ($verdict -eq 'defer') { continue }
            if ($verdict -eq 'amended') { $note = "AMENDED STEP ${sid}: $note"; $amended += $sid } else { $note = "HELD STEP ${sid}: $note" }
            $notes += $note
            if ($note -notin $said) { Say $note; $said += $note }
        }
    }
    $active = @($active | Select-Object -First $Jobs)
    $batch = @($active)
    if ($batch.Count -lt $Jobs) {
        foreach ($line in @(Invoke-Pick ready $pickDir --max $Jobs --active ($active -join ',') --skip ((@($skip) + @($passed)) -join ','))) {
            if ($line) { $batch += ($line | ConvertFrom-Json).id }
        }
    }
    # The plan branch moved during selection: check and select again.
    if ("$(git -C $RepoRoot rev-parse "refs/heads/$Branch")".Trim() -ne $checkedRev) { continue }
    if ($batch.Count -eq 0) {
        $summary = Invoke-Pick summary $pickDir; $code = $LASTEXITCODE
        Say "no step to run: $summary"
        if ($code -ne 0 -and $amended.Count -gt 0) { Say "WAITING FOR AMENDMENT RECONCILIATION: $($amended -join ' ') (not an operator gate)" }
        if ($code -eq 0) {
            Say 'ALL STEPS DONE'; $result = 0
            $accCode = Invoke-Checkpoint 'acceptance'   # a target without test-levels.toml: nothing to do
            if ($accCode -eq 13) { $result = 13 } elseif ($accCode -ne 0) { $result = 11 }
        }
        elseif ($waitingOps.Count -gt 0 -or $code -eq 12) { Say "WAITING FOR OPERATOR: $($waitingOps -join ' ') (do the action, then run again)"; $result = 12 }
        else { Say 'BLOCKED or waiting'; $result = 11 }
        break
    }

    $iter++
    Say "batch ${iter}: $($batch -join ' ')"
    $procs = @{}
    $batchDir = Join-Path $Work 'batch'   # markers of the batch: STEP.done, STEP.xwait (lib/checkpoint.py escalate)
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $batchDir
    New-Item -ItemType Directory -Force $batchDir | Out-Null
    foreach ($sid in $batch) {
        $logf = Join-Path $Work "logs/worker-$sid.out"
        Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $Work "results/$sid")
        $procs[$sid] = Start-Process -FilePath 'pwsh' -PassThru -NoNewWindow -RedirectStandardOutput $logf -ArgumentList @(
            '-NoProfile', '-File', "`"$PSCommandPath`"", '-Repo', "`"$RepoRoot`"", '-Plan', $Plan, '-Agent', $Agent, '-Jobs', $Jobs, '-Worker', $sid, '-Checked', $checkedRev, '-Peers', ($batch -join ','))
    }
    foreach ($sid in $batch) { $procs[$sid].WaitForExit() }
    $limited = $false; $progressed = $false
    foreach ($sid in $batch) {
        $logf = Join-Path $Work "logs/worker-$sid.out"
        if (Test-Path $logf) { Say-Block (Get-Content $logf -Raw) }
        $rf = Join-Path $Work "results/$sid"
        $r = if (Test-Path $rf) { (Get-Content $rf -Raw).Trim() } else { '' }
        if ($r -eq 'limit') { $limited = $true }
        if ($r -eq 'done') { $progressed = $true }
        if ($r -eq 'wait') { $skip += $sid; $waitingOps += $sid }
        if ($r -eq 'unavailable') { $skip += $sid }
    }
    Say "batch $iter finished; spent `$$(Get-Spent)"
    if ($limited) {
        if ($OnLimit -eq 'handoff') { Say "$Agent hit a usage limit. Run again with another agent: -Agent claude|codex|copilot"; $result = 75; break }
        $remaining = if ($env:LIMIT_SLEEP_SECS) { [int]$env:LIMIT_SLEEP_SECS } else { 900 }
        Say "usage limit: sleeping ${remaining}s"
        while ($remaining -gt 0 -and -not (Test-Path (Join-Path $Work 'PAUSE')) -and -not (Test-Path (Join-Path $Work 'STOP'))) { Start-Sleep -Seconds 5; $remaining -= 5 }
        $iter--; continue
    }
    if ($progressed) { $stall = 0 } else { $stall++ }
    if ($stall -ge 6) { Say "stall breaker: $stall batches without progress"; $result = 11; break }
    Start-Sleep -Seconds 1
}
foreach ($note in $notes) { Say $note }   # repeat at exit: revisions and next action
Say "finished (exit $result). spent `$$(Get-Spent). log: $(Join-Path $Work 'driver.out')"
$LockHandle.Dispose()
exit $result
