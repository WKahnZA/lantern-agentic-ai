# nightly_export.ps1 - unit 24 (16 Oct 2026; tracker F-17). Unit 43 (20 Oct 2026): a manual "export now" tool, nothing more.
# 20 Oct 2026, unit 43: -Register is gone, and the scheduled task with it. A backup must not depend on a person's machine: the dev-box
# task never ran (the dev box is off at night, and the task needed a signed-in person). Production's backup lives in the templates and
# needs no machine: zone redundancy, continuous backup, the read copy and the event archive (infra/bicep; docs/bcdr.md). The demo's
# backup is Cosmos DB continuous backup (7 days) plus one checked export copy in Sweden Central, taken by hand on 19 Oct. The old
# dev-box task is removed.
# One run: export every event (export_events.py) -> check it against the live store (--check) -> copy that day's two files to the
# backup account in Sweden Central (inside the EU, outside France Central - decision 9j) -> read the copy back (names and sizes) ->
# one log line. It stops at the first failure and exits 1. Runs as the signed-in person (az login on the dev box).
# Dev box, in <repo>\data:
#   powershell -ExecutionPolicy Bypass -File nightly_export.ps1 -DryRun        what it would do; reads nothing, writes nothing
#   powershell -ExecutionPolicy Bypass -File nightly_export.ps1                 one export now (about 2-3 minutes)
# OK: "EXPORT OK: <n> events, check passed, 2 files in <account>/events" and a line in backup\export.log (runs before unit 43 logged to
# backup\nightly.log, which stays as it is).
param(
    [string]$Account = "stmuseumbkpsdc",       # the backup account of operations-steps part 3 (Sweden Central)
    [string]$Container = "events",
    [switch]$DryRun
)
$ErrorActionPreference = "Stop"
$inv = [System.Globalization.CultureInfo]::InvariantCulture     # dates and numbers the same on every machine
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $here
$log = Join-Path $here "backup\export.log"
$day = (Get-Date).ToString("yyyy-MM-dd", $inv)                    # the local day, as export_events.py names its files
function Note($msg) { $line = [string]::Format($inv, "{0}  {1}", (Get-Date).ToString("yyyy-MM-dd HH:mm:ss", $inv), $msg); Write-Host $line; if (-not $DryRun) { New-Item -ItemType Directory -Force -Path (Split-Path $log) | Out-Null; Add-Content -Path $log -Value $line } }

if ($DryRun) {
    Write-Host "DRY RUN - would run: python export_events.py ; python export_events.py --check ; copy backup\events-$day* to $Account/$Container ; list and compare sizes ; log to $log"
    exit 0
}

Note "start (day $day, account $Account)"
python export_events.py
if ($LASTEXITCODE -ne 0) { Note "FAILED: export_events.py exit $LASTEXITCODE"; exit 1 }
python export_events.py --check
if ($LASTEXITCODE -ne 0) { Note "FAILED: the export's check (export_events.py --check) exit $LASTEXITCODE"; exit 1 }
$files = @(Get-ChildItem -Path (Join-Path $here "backup") -Filter "events-$day*")
if ($files.Count -lt 2) { Note "FAILED: expected that day's export and its manifest, found $($files.Count) file(s)"; exit 1 }
$mf = $files | Where-Object { $_.Name -like "*.manifest.json" } | Select-Object -First 1
if (-not $mf) { Note "FAILED: no manifest among that day's files"; exit 1 }
az storage blob upload-batch -d $Container -s backup --account-name $Account --auth-mode login --overwrite true --pattern "events-$day*" --output none
if ($LASTEXITCODE -ne 0) { Note "FAILED: the copy to $Account/$Container (az storage blob upload-batch exit $LASTEXITCODE)"; exit 1 }
# always an array: none, one or many blobs, in Windows PowerShell 5.1 (one array object) and PowerShell 7 (enumerated) alike
$remote = @(az storage blob list -c $Container --account-name $Account --auth-mode login --prefix "events-$day" --query "[].{n:name,s:properties.contentLength}" -o json | ConvertFrom-Json | ForEach-Object { $_ })
if ($LASTEXITCODE -ne 0) { Note "FAILED: reading the copy back"; exit 1 }
foreach ($f in $files) {
    $r = $remote | Where-Object { $_.n -eq $f.Name } | Select-Object -First 1
    if (-not $r -or [int64]$r.s -ne $f.Length) { Note ([string]::Format($inv, "FAILED: {0} - local {1} bytes, copy {2}", $f.Name, $f.Length, $(if ($r) { $r.s } else { "missing" }))); exit 1 }
}
$manifest = Get-Content $mf.FullName -Raw | ConvertFrom-Json
Note ([string]::Format($inv, "EXPORT OK: {0} events, check passed, {1} files in {2}/{3}", $manifest.events, $files.Count, $Account, $Container))
exit 0
