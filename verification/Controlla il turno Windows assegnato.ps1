param([switch]$Attendi)
$ErrorActionPreference = 'Stop'
$repo = 'lprati70/codex'
$branch = 'verify/windows-70625-residui-20261231-r3'
if ($env:GITHUB_REPOSITORY -cne $repo -or $env:GITHUB_REF -cne "refs/heads/$branch" -or $env:GITHUB_EVENT_NAME -cne 'workflow_dispatch' -or $env:GITHUB_RUN_ID -notmatch '^[1-9][0-9]+$' -or $env:GITHUB_RUN_ATTEMPT -cne '1') {
    throw 'Unexpected workflow context for the fourth Stop hook.'
}
$control = 'contents/verification/Assegnazione%20quarto%20hook.txt?ref=' + [uri]::EscapeDataString($branch)
$firstOwner = 'github:fourth-hook-20261231-r3'
$thisOwner = 'github-run:' + $env:GITHUB_RUN_ID
$deadline = [DateTime]::UtcNow.AddMinutes(15)
do {
    $owner = gh api -H 'Accept: application/vnd.github.raw+json' "repos/$repo/$control"
    if ($LASTEXITCODE -ne 0) { throw 'Cannot verify the live assignment.' }
    if ($owner -ceq $thisOwner) { break }
    if (!$Attendi -or $owner -cne $firstOwner -or [DateTime]::UtcNow -ge $deadline) {
        throw 'This runner does not own the fourth Stop hook.'
    }
    Start-Sleep -Seconds 15
} while ($true)

function Assert-NoEarlierTurn([string]$priorId, [string]$expectedHead) {
    $prior = gh api "repos/$repo/actions/runs/$priorId" | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or $prior.head_sha -cne $expectedHead -or $prior.run_attempt -ne 1) {
        throw 'Could not verify the earlier run.'
    }
    $priorJobs = gh api "repos/$repo/actions/runs/$priorId/jobs?filter=all&per_page=100" | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or $null -eq $priorJobs -or @($priorJobs.jobs).Count -ne $priorJobs.total_count) {
        throw 'Incomplete job list from the earlier run.'
    }
    foreach ($job in $priorJobs.jobs) {
        if (!$job.steps -and $job.status -ne 'queued') { throw 'Cannot establish the earlier job stage.' }
        foreach ($step in $job.steps) {
            if ($step.name -eq 'Verify exclusive assignment before starting the graphical turn' -and ($step.status -eq 'in_progress' -or $step.conclusion -eq 'success')) {
                throw 'The earlier run has reached its assignment gate.'
            }
            if ($step.name -eq 'Observe the fourth Stop hook and require four actual acknowledgements' -and ($step.status -eq 'in_progress' -or $step.conclusion -in @('success','failure','cancelled','timed_out'))) {
                throw 'The earlier run has reached the graphical turn.'
            }
        }
    }
    Write-Host "EARLIER_FOURTH_HOOK run=$priorId jobs=$($priorJobs.total_count) head=$expectedHead"
}

Assert-NoEarlierTurn '53005615194' 'e31b629a6a38bf1b1a7bce8e11ee1f1fa7e41b3b'
$pushHead = '050e16aeee475699dbbefc825a4e2e2ed2484db8'
$other = gh api "repos/$repo/actions/runs?event=push&head_sha=$pushHead&per_page=100" | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $null -eq $other -or @($other.workflow_runs).Count -ne $other.total_count -or $other.total_count -gt 1) {
    throw 'Could not verify the earlier push.'
}
foreach ($run in $other.workflow_runs) {
    if ($run.head_branch -cne $branch -or $run.event -cne 'push') { throw 'Unexpected earlier push identity.' }
    Assert-NoEarlierTurn ([string]$run.id) $pushHead
}
Write-Host "EXCLUSIVE_FOURTH_HOOK owner=$owner run=$env:GITHUB_RUN_ID priorPushRuns=$($other.total_count)"
