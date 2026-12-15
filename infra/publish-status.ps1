# publish-status.ps1 - v1.2, 8 Oct 2026 night (v1.2: -Info reads every entry of data\fixtures\museum-info.json - all 40 - instead of a fixed four;
# -Summary prints one line per entry and the count of public ones; v1.1: no middle dot - the console's code page shows it as two characters) - why is this object (not) public? Asks the publishing sequence for its own decision.
# Dev box, any folder:   <repo>\infra\publish-status.ps1 INFO-0024
#                        <repo>\infra\publish-status.ps1 INFO-0024 -Run     (also starts one publication by hand)
#                        <repo>\infra\publish-status.ps1 -Info             (every practical-information entry - all 40)
# <repo>\infra\publish-status.ps1 -Info -Summary (one line per entry + how many are public)
# Read-only without -Run. Prints, per object: the sequence's action (publish · republish · withdraw · nothing), why, what blocks
# it, the gate's sequence numbers, and whether the public index holds the document today.
param(
    [Parameter(Position = 0)] [string[]]$Ref,
    [switch]$Info,
    [switch]$Summary,
    [switch]$Run
)

$ErrorActionPreference = "Stop"
$root  = Split-Path $PSScriptRoot -Parent
$check = Join-Path $root "data\public_index_check.py"
$app   = "func-saga-museum-demo-frc"
$rg    = "rg-museum-demo"
$f     = "https://func-saga-museum-demo-frc-efc9ftdsdsdwc7fh.francecentral-01.azurewebsites.net"

if ($Info) {
    # v1.2: every entry of the fixture, not a fixed four (rule 2 of the night routine - deferred three times, done 8 Oct)
    $infoFile = Join-Path $root "data\fixtures\museum-info.json"
    if (-not (Test-Path $infoFile)) { Write-Host "  $infoFile not found" -ForegroundColor Red; exit 1 }
    $infoJson = Get-Content $infoFile -Raw -Encoding UTF8 | ConvertFrom-Json
    $entries = if ($infoJson -is [array]) { $infoJson } elseif ($infoJson.entries) { $infoJson.entries } else { @($infoJson.PSObject.Properties | ForEach-Object { $_.Value }) | Select-Object -First 1 }
    $Ref = @($entries | ForEach-Object { $_.ref } | Where-Object { $_ })
    Write-Host ("information entries in the fixture: {0}" -f $Ref.Count)
}
if (-not $Ref -or $Ref.Count -eq 0) { Write-Host "Give an object reference, e.g.  .\infra\publish-status.ps1 INFO-0024   (or -Info for the information entries)"; exit 1 }

Write-Host "== 1. The function key =="
$k = az functionapp keys list -n $app -g $rg --query functionKeys.default -o tsv
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($k)) { Write-Host "  could not read the function key" -ForegroundColor Red; exit 1 }
$h = @{ "x-functions-key" = $k }
Write-Host "  ok"

$summaryRows = @()
foreach ($r in $Ref) {
    if ($Summary) {
        try { $d = Invoke-RestMethod -Uri "$f/api/publish/status?ref=$r" -Headers $h } catch { $summaryRows += [pscustomobject]@{ ref = $r; action = "ERROR"; public = "?"; why = $_.Exception.Message }; continue }
        $summaryRows += [pscustomobject]@{ ref = $r; action = $d.action; public = $d.is_public; ready = $d.ready; why = $d.why }
        continue
    }
    Write-Host "`n== 2. The sequence's decision for $r =="
    try {
        $d = Invoke-RestMethod -Uri "$f/api/publish/status?ref=$r" -Headers $h
    } catch {
        Write-Host "  status call failed: $($_.Exception.Message)" -ForegroundColor Red
        if ($_.ErrorDetails) { Write-Host $_.ErrorDetails.Message }
        continue
    }
    $dec = $d
    Write-Host ("  action      : {0}" -f $dec.action)
    Write-Host ("  why         : {0}" -f $dec.why)
    $blocked = @($dec.blocked_by) -join ", "
    Write-Host ("  blocked by  : {0}" -f $(if ($blocked) { $blocked } else { "-" }))
    Write-Host ("  ready/public: {0} / {1}" -f $dec.ready, $dec.is_public)
    Write-Host ("  seq validated {0} - rights {1} - published {2}" -f $dec.validated_seq, $dec.rights_seq, $dec.published_seq)
    if ($Run) {
        Write-Host "  starting one publication by hand (the timer's instance id; harmless if nothing is due)..."
        try {
            $s = Invoke-RestMethod -Method Post -Uri "$f/api/publish/run?ref=$r" -Headers $h
            Write-Host ("  started: {0}" -f ($s | ConvertTo-Json -Compress -Depth 3))
        } catch {
            Write-Host "  run failed: $($_.Exception.Message)" -ForegroundColor Red
            if ($_.ErrorDetails) { Write-Host $_.ErrorDetails.Message }
        }
    }
}

Write-Host "`n== 3. The public index$(if ($Run) { ', 30 seconds later' }) =="
if ($Run) { Start-Sleep -Seconds 30 }
python $check --count
Write-Host "`nKeep everything above."

if ($Summary -and $summaryRows.Count -gt 0) {
    $summaryRows | Format-Table -AutoSize ref, action, ready, public, why | Out-String -Width 200 | Write-Host
    $pub = @($summaryRows | Where-Object { "$($_.public)" -eq "True" }).Count
    Write-Host ("public today: {0} of {1}   (action 'nothing' + public = settled; 'publish' = waiting for the timer; 'withdraw' = leaving)" -f $pub, $summaryRows.Count)
}
