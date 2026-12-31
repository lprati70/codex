$ErrorActionPreference = 'Stop'
if ($env:GITHUB_REPOSITORY -cne 'lprati70/codex' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or
    $env:USERNAME -ine 'runneradmin' -or !(Test-Path -LiteralPath 'C:\Collaudo\runner-70625.json')) {
    throw 'Expected the disposable hosted Windows machine'
}
$base = Join-Path $env:RUNNER_TEMP '70625-report'
$evidence = Join-Path $env:RUNNER_TEMP '70625-gui-evidence'
$bin = Join-Path $env:RUNNER_TEMP 'test-cli\codex.exe'
$env:GUI_TEST_CASE = 'fourth'
$declaration = 'C:\Prova\Sessione.toml'
$originalConfig = [IO.File]::ReadAllText($declaration)
if ($originalConfig -match '\[mcp_servers\.lab\]' -or !(Test-Path $bin)) { throw 'Unexpected fixture or candidate' }

function Invoke-FourthHookArm([string]$name) {
    $out = Join-Path $base $name
    New-Item -ItemType Directory -Path $out | Out-Null
    Copy-Item -LiteralPath $declaration -Destination (Join-Path $out 'Sessione.toml')
    # The child has the original PowerShell execution policy of this hosted image.
    & powershell.exe -NoProfile -File 'C:\Prova\Runner grafico.ps1' 2>&1 | Tee-Object -FilePath (Join-Path $out 'Console Windows.txt') | Out-Host
    $code = $LASTEXITCODE
    if (Test-Path -LiteralPath $evidence) {
        Move-Item -LiteralPath $evidence -Destination (Join-Path $out 'Tracce')
    }
    $path = Join-Path $out 'Tracce\Riscontro quarto hook.json'
    if (!(Test-Path -LiteralPath $path)) { throw "No graphical evidence from $name (exit $code)" }
    $result = Get-Content -Raw -LiteralPath $path | ConvertFrom-Json
    [PSCustomObject]@{ code=$code; result=$result }
}

$first = Invoke-FourthHookArm 'Configurazione originale'
if ($first.code -eq 0 -and $first.result.pass) { exit 0 }
$r = $first.result
$dormant = @($r.decisions | Where-Object { $_.detail -match 'skip_dormant_private_stdio' })
$node = @($r.servers | Where-Object name -eq 'node_repl')
$cua = @($r.servers | Where-Object name -eq 'cua_repl')
if (!$r.completedAt -or !$r.turn -or !$r.candidatePeer -or $r.exact -ne 3 -or $dormant.Count -ne 1 -or
    $node.Count -ne 1 -or @($node[0].dispatch).Count -ne 3 -or $cua.Count -ne 1 -or @($cua[0].dispatch).Count -ne 0) {
    throw 'The first trace does not establish a dormant CUA cleanup in the measured turn'
}
Write-Host "DORMANT_CUA_CONFIRMED thread=$($r.thread) turn=$($r.turn)"
if (Get-Process ChatGPT,Codex -ErrorAction SilentlyContinue) { throw 'The first isolated session is still running' }
$stamp = '70625base' + $env:GITHUB_RUN_ID
$sentinel = Get-Content -LiteralPath 'C:\Collaudo\runner-70625.json' -Raw
Rename-Item -LiteralPath 'C:\Collaudo' -NewName $stamp
New-Item -ItemType Directory -Path 'C:\Collaudo' | Out-Null
[IO.File]::WriteAllText('C:\Collaudo\runner-70625.json',$sentinel)
foreach ($entry in @('.codex','cua_repl.ndjson','node_repl.ndjson','Dato.txt','check-session.json')) {
    $file = Join-Path $env:USERPROFILE $entry
    if (Test-Path -LiteralPath $file) { Rename-Item -LiteralPath $file -NewName ($entry+'.'+$stamp) }
}
$section = '[mcp_servers.cua_repl]'
if ([regex]::Matches($originalConfig,[regex]::Escape($section)).Count -ne 1) { throw 'Missing CUA section' }
$live = $originalConfig.Replace($section,($section + [char]10 + 'required = true'))
[IO.File]::WriteAllText($declaration,$live,[Text.UTF8Encoding]::new($false))
$second = Invoke-FourthHookArm 'Connessione CUA richiesta'
if ($second.code -ne 0 -or !$second.result.pass) { throw 'The live CUA fourth hook failed' }
Write-Host "FOURTH_HOOK_COMPARISON_PASS baseline=$($r.turn) live=$($second.result.turn)"
exit 0
