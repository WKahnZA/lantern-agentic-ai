# cosmos-backup.ps1 - unit 24 (16 Oct 2026; tracker F-18). The event store's backup policy: READ it, then (on Alex's word) switch it
# to CONTINUOUS backup, 7-day tier (point-in-time restore to any second of the last seven days, by us, without a support ticket).
# ONE WAY: "Migration is one-way and can't be reversed" (Microsoft Learn; operations-steps-2026-10-19.md part 5). The 7-day tier has no
# backup-storage charge; each restore is charged. Continuous backups stay in France Central (the export's copy in Sweden Central is
# the out-of-region copy - nightly_export.ps1). Always gives the tier: without it the default is 30 days.
# Dev box or laptop (az login), in <repo>\infra:
#   powershell -ExecutionPolicy Bypass -File cosmos-backup.ps1            read-only: the policy now (Periodic or Continuous, tier, migration)
#   powershell -ExecutionPolicy Bypass -File cosmos-backup.ps1 -Apply     the one-way switch, then waits for the migration (up to 60 min)
param([switch]$Apply, [int]$WaitMinutes = 60, [string]$Rg = "rg-museum-demo", [string]$Account = "cosmos-museum-demo-frc")
$ErrorActionPreference = "Stop"
function Policy { $j = az cosmosdb show -g $Rg -n $Account --query "backupPolicy" -o json; if ($LASTEXITCODE -ne 0) { Write-Host "cannot read $Account" -ForegroundColor Red; exit 1 }; return ($j | ConvertFrom-Json) }
$p = Policy
$tier = if ($p.continuousModeProperties) { $p.continuousModeProperties.tier } else { "-" }
$mig = if ($p.migrationState) { "$($p.migrationState.status) -> $($p.migrationState.targetType)" } else { "none" }
Write-Host ("POLICY: type {0} · tier {1} · migration {2}" -f $p.type, $tier, $mig)
if (-not $Apply) { if ($p.type -eq "Continuous") { Write-Host "Already continuous: nothing to switch." -ForegroundColor Green } else { Write-Host "Read-only. The switch is -Apply, and it is ONE WAY." -ForegroundColor Yellow }; exit 0 }
if ($p.type -eq "Continuous") { Write-Host "Already continuous ($tier): nothing to do." -ForegroundColor Green; exit 0 }
Write-Host "SWITCHING to Continuous, tier Continuous7Days - one way, it cannot be undone." -ForegroundColor Yellow
$bp = "--backup-policy-type", "Continuous"
$tr = "--continuous-tier", "Continuous7Days"
az cosmosdb update -g $Rg -n $Account @bp @tr --output none
if ($LASTEXITCODE -ne 0) { Write-Host "the update failed - nothing changed" -ForegroundColor Red; exit 1 }
$deadline = (Get-Date).AddMinutes($WaitMinutes)
do {
    Start-Sleep -Seconds 60
    $p = Policy
    $st = if ($p.migrationState) { $p.migrationState.status } else { "none" }
    Write-Host ("  {0}  type {1} · migration {2}" -f (Get-Date -Format "HH:mm"), $p.type, $st)
} while ($p.type -ne "Continuous" -and (Get-Date) -lt $deadline)
if ($p.type -eq "Continuous") {
    $tier = $p.continuousModeProperties.tier
    if ($tier -ne "Continuous7Days") { Write-Host "CONTINUOUS, but the tier reads $tier - run -Apply again to set the 7-day tier (Learn: tiers can be switched)." -ForegroundColor Yellow; exit 1 }
    Write-Host "DONE: Continuous, Continuous7Days. Point-in-time restore is available from now on (the drill needs a day of history)." -ForegroundColor Green; exit 0
}
Write-Host "Still migrating after $WaitMinutes min - Azure keeps going; run this script without -Apply later to read it." -ForegroundColor Yellow; exit 0
