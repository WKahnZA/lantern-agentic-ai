# saga-check.ps1 - v1.2, 5 Oct 2026 (v1.2: step 3 only with -Run) - why has the publishing sequence not written the first public copy?
# Dev box, any folder: <repo>\infra\saga-check.ps1 (or.\infra\saga-check.ps1 from the repo root)
# Read-only. With -Run, step 3 starts one publication by hand (the same orchestration the timer starts; since sequence v0.1.2 it
# uses the timer's instance id, so running it twice is harmless).
# Prints: 1 what the gate thinks is pending - 2 the sequence's own decision for Lion au serpent -
#         3 a manual run of the publication - 4 the public index count 30 seconds later.

param([switch]$Run)

$ErrorActionPreference = "Stop"
$root  = Split-Path $PSScriptRoot -Parent          # v1.1: works from any folder (first run was started inside infra\)
$check = Join-Path $root "data\public_index_check.py"
$app = "func-saga-museum-demo-frc"
$rg  = "rg-museum-demo"
$ref = "MNAR-2026.10.2"
$f   = "https://func-saga-museum-demo-frc-efc9ftdsdsdwc7fh.francecentral-01.azurewebsites.net"

Write-Host "== 1. What the gate thinks is pending (from the store) =="
python $check --pending

Write-Host "`n== 2. The sequence's own decision for $ref =="
$k = az functionapp keys list -n $app -g $rg --query functionKeys.default -o tsv
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($k)) { Write-Host "  could not read the function key" -ForegroundColor Red; exit 1 }
$h = @{ "x-functions-key" = $k }
try {
    $d = Invoke-RestMethod -Uri "$f/api/publish/status?ref=$ref" -Headers $h
    $d | ConvertTo-Json -Depth 5
} catch {
    Write-Host "  status call failed: $($_.Exception.Message)" -ForegroundColor Red
    if ($_.ErrorDetails) { Write-Host $_.ErrorDetails.Message }
}

if (-not $Run) {
    Write-Host "`n== 3. (skipped - add -Run to start one publication by hand) =="
} else {
Write-Host "`n== 3. Start the publication by hand (the same orchestration the timer starts) =="
try {
    $r = Invoke-RestMethod -Method Post -Uri "$f/api/publish/run?ref=$ref" -Headers $h
    Write-Host "  started: $($r.id)"
    Start-Sleep -Seconds 5
    try {
        $s = Invoke-RestMethod -Uri $r.statusQueryGetUri
        Write-Host "  orchestration status after 5 s: $($s.runtimeStatus)"
        if ($s.output) { Write-Host "  output: $($s.output | ConvertTo-Json -Depth 5 -Compress)" }
    } catch { Write-Host "  (status address not readable yet: $($_.Exception.Message))" }
} catch {
    Write-Host "  run failed: $($_.Exception.Message)" -ForegroundColor Red
    if ($_.ErrorDetails) { Write-Host $_.ErrorDetails.Message }
}
}

Write-Host "`n== 4. Public index count$(if ($Run) { ', 30 seconds later' }) =="
if ($Run) { Start-Sleep -Seconds 30 }
python $check --count
Write-Host "`nKeep everything above."
