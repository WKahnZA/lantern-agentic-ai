# restore-drill.ps1 - unit 24 (16 Oct 2026; tracker F-19). The restore drill as ONE script, timed: it restores the event store to a point
# in time into a NEW account (in its own resource group), gives it a private door and the signed-in person a data role, replays the
# events into the read model, and compares the restored store with the live one at the restore point (data\drill_compare.py).
# It prints and writes the MEASURED recovery times: RTO = declared -> restored, readable and proven; RPO = the restore point minus the
# newest event the restored store holds. Steps A-C of operations-steps-2026-10-19.md part 6, same commands and names; D-G stay manual.
# Needs: continuous backup on (cosmos-backup.ps1 -Apply) for at least a day. Billable while the drill account exists: -Cleanup deletes it.
# The live store is only READ. Nothing is deployed to an app.
# Dev box (the stores are private), in <repo>\infra:
#   powershell -ExecutionPolicy Bypass -File restore-drill.ps1 -Probe      read-only: the policy and the oldest restorable time
#   powershell -ExecutionPolicy Bypass -File restore-drill.ps1 -Run        the drill (often 20-60 min, mostly Azure's restore)
#   powershell -ExecutionPolicy Bypass -File restore-drill.ps1 -Cleanup    deletes the drill resource group (and so the drill account)
param(
    [switch]$Probe, [switch]$Run, [switch]$Cleanup,
    [string]$At = "",                                 # the restore point, UTC ISO (default: ten minutes ago)
    [string]$Rg = "rg-museum-demo", [string]$Account = "cosmos-museum-demo-frc",
    [string]$DrillRg = "rg-museum-drill-frc", [string]$Target = "cosmos-museum-drill-frc",
    [string]$Vnet = "vnet-museum-demo-frc", [string]$Subnet = "snet-pe"
)
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$data = Join-Path (Split-Path $here) "data"
function Stamp { (Get-Date).ToUniversalTime() }
function Fail($m) { Write-Host "STOPPED: $m" -ForegroundColor Red; exit 1 }

if (-not ($Probe -or $Run -or $Cleanup)) { Write-Host "Give -Probe, -Run or -Cleanup (see the header)."; exit 1 }

if ($Probe) {
    $p = az cosmosdb show -g $Rg -n $Account --query "backupPolicy.type" -o tsv
    Write-Host "backup policy: $p"
    $r = az cosmosdb restorable-database-account list --account-name $Account --query "[0].{created:creationTime,oldest:oldestRestorableTime}" -o json | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or -not $r) { Write-Host "no restorable account found - continuous backup is not on yet (cosmos-backup.ps1 -Apply)" -ForegroundColor Yellow; exit 0 }
    Write-Host ("restorable: oldest point {0} (account created {1})" -f $r.oldest, $r.created) -ForegroundColor Green
    $taken = az cosmosdb check-name-exists --name $Target
    Write-Host ("drill account name {0}: {1}" -f $Target, $(if ($taken -eq "true") { "TAKEN - pass -Target with another name" } else { "free" }))
    exit 0
}

if ($Cleanup) {
    $exists = az group exists -n $DrillRg
    if ($exists -ne "true") { Write-Host "nothing to delete: $DrillRg does not exist"; exit 0 }
    az group delete -n $DrillRg --yes --no-wait
    Write-Host "deleting $DrillRg (the drill account and its endpoint) - billing stops when it is gone" -ForegroundColor Green
    exit 0
}

# ------------------------------------------------------------------------------------------------------------------ the drill
$t0 = Stamp
if (-not $At) { $At = $t0.AddMinutes(-10).ToString("s") + "Z" }
Write-Host ("DRILL declared {0:HH:mm:ss}Z - restore point {1}" -f $t0, $At)
if ((az cosmosdb show -g $Rg -n $Account --query "backupPolicy.type" -o tsv) -ne "Continuous") { Fail "the live store is not on continuous backup (cosmos-backup.ps1 -Apply, a day before)" }

az group create -n $DrillRg -l francecentral --output none
if ($LASTEXITCODE -ne 0) { Fail "could not create $DrillRg" }
# A - restore into a new account, with no public network access (the subscription's policy wants it; Learn: otherwise it is public)
$src = "--account-name", $Account, "--location", "France Central"
$dst = "--target-database-account-name", $Target, "-g", $DrillRg
$opt = "--restore-timestamp", ($At -replace "Z$", "+0000")
$pna = "--public-network-access", "Disabled"
az cosmosdb restore @src @dst @opt @pna --output none
if ($LASTEXITCODE -ne 0) { Fail "the restore failed (a RequestDisallowedByPolicy line names the policy)" }
$tA = Stamp
Write-Host ("A restored        {0:HH:mm:ss}Z  ({1:N1} min)" -f $tA, ($tA - $t0).TotalMinutes)

# B - a private door from the VNet, and the signed-in person's data role (a restore brings back neither)
$snet = az network vnet subnet show -g $Rg --vnet-name $Vnet -n $Subnet --query id -o tsv
$cid = az cosmosdb show -n $Target -g $DrillRg --query id -o tsv
$pe = "pe-$Target"
$tgt = "--private-connection-resource-id", $cid
$grp = "--group-id", "Sql", "-l", "francecentral"
$cn = "--connection-name", "$pe-conn", "--subnet", $snet
az network private-endpoint create -n $pe -g $DrillRg @tgt @grp @cn --output none
if ($LASTEXITCODE -ne 0) { Fail "the private endpoint failed" }
$zone = "privatelink", "documents", "azure", "com" -join "."
$zid = az network private-dns zone list --query "[?name=='$zone'].id | [0]" -o tsv
$zg = "--endpoint-name", $pe, "-n", "default"
$zz = "--private-dns-zone", $zid, "--zone-name", "documents"
az network private-endpoint dns-zone-group create -g $DrillRg @zg @zz --output none
if ($LASTEXITCODE -ne 0) { Fail "the DNS zone group failed" }
$me = az ad signed-in-user show --query id -o tsv
$who = "--principal-id", $me, "--scope", "/"
$rd = "--role-definition-name", "Cosmos DB Built-in Data Contributor"
az cosmosdb sql role assignment create -a $Target -g $DrillRg @who @rd --output none
if ($LASTEXITCODE -ne 0) { Fail "the data role failed" }
$tB = Stamp
Write-Host ("B door and role   {0:HH:mm:ss}Z  ({1:N1} min)" -f $tB, ($tB - $tA).TotalMinutes)

# C - replay the events into the read model, then prove the restored store against the live one (retries while the role propagates)
$ep = az cosmosdb show -n $Target -g $DrillRg --query documentEndpoint -o tsv
Push-Location $data
$ok = $false
for ($i = 1; $i -le 10 -and -not $ok; $i++) {
    $env:COSMOS_ENDPOINT = $ep
    python load_events.py --replay
    $rc = $LASTEXITCODE
    Remove-Item Env:\COSMOS_ENDPOINT
    if ($rc -eq 0) { $ok = $true } else { Write-Host "  replay not yet possible (attempt $i) - the role may still be propagating; waiting 60 s"; Start-Sleep -Seconds 60 }
}
if (-not $ok) { Pop-Location; Fail "the replay never ran - read the last error above" }
$tR = Stamp
python drill_compare.py --restored $ep --at $At --out (Join-Path $data ("backup\drill-" + $t0.ToString("yyyyMMdd-HHmm") + ".json"))
$cmp = $LASTEXITCODE
Pop-Location
$tC = Stamp
Write-Host ("C replayed+proven {0:HH:mm:ss}Z  ({1:N1} min)" -f $tC, ($tC - $tB).TotalMinutes)
$minutes = [ordered]@{ declared = $t0.ToString("s") + "Z"; restore_point = $At; restored = $tA.ToString("s") + "Z"; door_and_role = $tB.ToString("s") + "Z";
    replayed = $tR.ToString("s") + "Z"; proven = $tC.ToString("s") + "Z"; rto_minutes = [math]::Round(($tC - $t0).TotalMinutes, 1); compare_exit = $cmp }
$path = Join-Path $data ("backup\drill-minutes-" + $t0.ToString("yyyyMMdd-HHmm") + ".json")
[System.IO.File]::WriteAllText($path, ($minutes | ConvertTo-Json), (New-Object System.Text.UTF8Encoding $false))
if ($cmp -ne 0) { Write-Host ("DRILL: the restored store does NOT match (see the differences above). RTO so far {0} min. Minutes: {1}" -f $minutes.rto_minutes, $path) -ForegroundColor Red; exit 1 }
Write-Host ("DRILL OK - RTO (measured) {0} min; RPO (measured) in the compare line above. Minutes: {1}. Next: -Cleanup today." -f $minutes.rto_minutes, $path) -ForegroundColor Green
