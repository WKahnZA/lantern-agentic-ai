# saga-diagnose.ps1 - v1.1
# Why does the publishing sequence answer 500 when an orchestration starts? The function app runs and reads the ledger
# (publish/status answered "publish"), so the suspect is the Durable task hub's storage: the Functions storage account
# stfuncmuseumfrc has public access off and ONE private endpoint (blob, 23 Sept) - Durable Functions also needs QUEUES and
# TABLES, and the host identity needs the queue and table data roles. This script (1) reads the exact error from Application
# Insights, (2) lists the storage account's doors and the host identity's roles, and (3) with -Fix adds what is missing:
# private endpoints for queue and table in snet-pe with their DNS zones, the two data roles, then restarts the app.
# Read-only without -Fix. Dev box, any folder: <repo>\infra\saga-diagnose.ps1 then, if told so... -Fix
# No "2>$null"; every az call checks its exit code.

param([switch]$Fix)

$ErrorActionPreference = "Stop"
$rg      = "rg-museum-demo"
$sub     = "00000000-0000-0000-0000-000000000000"
$app     = "func-saga-museum-demo-frc"
$appi    = "appi-museum-demo-frc"
$st      = "stfuncmuseumfrc"
$vnet    = "vnet-museum-demo-frc"
$subnet  = "snet-pe"
$stId    = "/subscriptions/$sub/resourceGroups/$rg/providers/Microsoft.Storage/storageAccounts/$st"

function Fail($msg) { Write-Host $msg -ForegroundColor Red; exit 1 }
function Rows($json) { if ([string]::IsNullOrWhiteSpace($json)) { return @() } ; return @(($json -join "") | ConvertFrom-Json) }

Write-Host "== 0. Checks =="
$acct = az account show --query "{name:name, id:id}" -o json | ConvertFrom-Json
if ($acct.id -ne $sub) { Fail "Wrong subscription: $($acct.name). Run: az account set --subscription $sub" }
Write-Host "  subscription $($acct.name)"

Write-Host "`n== 1. The exact error, from Application Insights (last 2 hours) =="
az extension add --name application-insights --upgrade --only-show-errors
$q1 = "exceptions | where timestamp > ago(2h) | project timestamp, operation_Name, type, outerMessage | order by timestamp desc | take 8"
$ex = az monitor app-insights query --app $appi -g $rg --analytics-query $q1 --query "tables[0].rows" -o json
if ($LASTEXITCODE -ne 0) { Write-Host "  (could not query Application Insights - continue with the other checks)" -ForegroundColor DarkYellow }
$rows = Rows $ex
if ($rows.Count -eq 0) { Write-Host "  no exceptions recorded in the last 2 hours" } else { foreach ($r in $rows) { Write-Host ("  {0}  {1}  {2}`n      {3}" -f $r[0], $r[1], $r[2], ($r[3] -replace "\s+", " ").Substring(0, [Math]::Min(400, ($r[3] -replace "\s+", " ").Length))) } }
$q2 = "traces | where timestamp > ago(2h) and (severityLevel >= 2 or message has 'Publish') | project timestamp, message | order by timestamp desc | take 12"
$tr = az monitor app-insights query --app $appi -g $rg --analytics-query $q2 --query "tables[0].rows" -o json
$rows = Rows $tr
Write-Host "  -- warnings, errors and sequence lines --"
if ($rows.Count -eq 0) { Write-Host "  none" } else { foreach ($r in $rows) { Write-Host ("  {0}  {1}" -f $r[0], ($r[1] -replace "\s+", " ").Substring(0, [Math]::Min(300, ($r[1] -replace "\s+", " ").Length))) } }

Write-Host "`n== 2. The Functions storage account: doors =="
az storage account show -n $st -g $rg --query "{publicNetworkAccess:publicNetworkAccess, sharedKeys:allowSharedKeyAccess}" -o table
if ($LASTEXITCODE -ne 0) { Fail "  Could not read the storage account." }
# v1.1: plain tab-separated output, one value per line - no JSON arrays (PowerShell 5.1 nests them and prints System.Object[])
$peFilter = "[?contains(privateLinkServiceConnections[0].privateLinkServiceId, '$st')]"
$peNames = @(az network private-endpoint list -g $rg --query "$peFilter.name" -o tsv | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
$doors   = @(az network private-endpoint list -g $rg --query "$peFilter.privateLinkServiceConnections[0].groupIds[0]" -o tsv | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
$pairs = @(); for ($i = 0; $i -lt $peNames.Count; $i++) { $pairs += "$($peNames[$i]) [$($doors[$i])]" }
Write-Host ("  private endpoints on {0}: {1}" -f $st, ($(if ($pairs.Count) { $pairs -join ", " } else { "none" })))
$needDoors = @("queue", "table") | Where-Object { $doors -notcontains $_ }
if ($needDoors.Count) { Write-Host ("  MISSING for Durable Functions: {0}" -f ($needDoors -join ", ")) -ForegroundColor Yellow } else { Write-Host "  queue and table doors present" }

Write-Host "`n== 3. The host identity (the one the Functions runtime uses for its storage) and its roles =="
$cid = az functionapp config appsettings list -n $app -g $rg --query "[?name=='AzureWebJobsStorage__clientId'].value | [0]" -o tsv
$cred = az functionapp config appsettings list -n $app -g $rg --query "[?name=='AzureWebJobsStorage__credential'].value | [0]" -o tsv
$acctName = az functionapp config appsettings list -n $app -g $rg --query "[?name=='AzureWebJobsStorage__accountName'].value | [0]" -o tsv
Write-Host "  AzureWebJobsStorage: accountName=$acctName credential=$cred clientId=$cid"
if ($cid) {
    $principal = az identity list --query "[?clientId=='$cid'].principalId | [0]" -o tsv
    $idName    = az identity list --query "[?clientId=='$cid'].name | [0]" -o tsv
} else {
    $principal = az functionapp identity show -n $app -g $rg --query principalId -o tsv
    $idName    = "system-assigned identity of $app"
}
if ([string]::IsNullOrWhiteSpace($principal)) { Fail "  Could not resolve the host identity's principal id." }
Write-Host "  host identity: $idName (principal $principal)"
$have = @(az role assignment list --assignee $principal --scope $stId --include-inherited --query "[].roleDefinitionName" -o tsv | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
Write-Host ("  roles on the storage account: {0}" -f ($(if ($have.Count) { $have -join ", " } else { "none" })))
$needRoles = @("Storage Queue Data Contributor", "Storage Table Data Contributor") | Where-Object { $have -notcontains $_ }
if ($needRoles.Count) { Write-Host ("  MISSING for Durable Functions: {0}" -f ($needRoles -join ", ")) -ForegroundColor Yellow } else { Write-Host "  queue and table roles present" }

if (-not $Fix) {
    Write-Host "`nRead-only run finished. Keep everything above. If the doors or roles are missing, the fix is:"
    Write-Host "    <repo>\infra\saga-diagnose.ps1 -Fix"
    exit 0
}

Write-Host "`n== 4. Fix: private endpoints and DNS for the missing doors =="
foreach ($door in $needDoors) {
    $pe   = "pe-$door-$st"
    $zone = "privatelink.$door.core.windows.net"
    az network private-endpoint create -n $pe -g $rg --vnet-name $vnet --subnet $subnet --private-connection-resource-id $stId --group-id $door --connection-name "$st-$door" --output none
    if ($LASTEXITCODE -ne 0) { Fail "  Private endpoint $pe failed." }
    Write-Host "  private endpoint $pe created in $subnet"
    $zoneExists = az network private-dns zone list -g $rg --query "[?name=='$zone'].name | [0]" -o tsv
    if ([string]::IsNullOrWhiteSpace($zoneExists)) {
        az network private-dns zone create -g $rg -n $zone --output none
        if ($LASTEXITCODE -ne 0) { Fail "  DNS zone $zone failed." }
        az network private-dns link vnet create -g $rg -n "link-$door-$vnet" -z $zone -v $vnet -e false --output none
        if ($LASTEXITCODE -ne 0) { Fail "  DNS zone link failed." }
        Write-Host "  DNS zone $zone created and linked to $vnet"
    } else { Write-Host "  DNS zone $zone exists" }
    az network private-endpoint dns-zone-group create -g $rg --endpoint-name $pe -n default --private-dns-zone $zone --zone-name $door --output none
    if ($LASTEXITCODE -ne 0) { Fail "  DNS zone group for $pe failed." }
    Write-Host "  DNS record for $pe registered"
}
if (-not $needDoors.Count) { Write-Host "  nothing to add" }

Write-Host "`n== 5. Fix: the two data roles for the host identity =="
foreach ($role in $needRoles) {
    az role assignment create --assignee-object-id $principal --assignee-principal-type ServicePrincipal --role $role --scope $stId --output none
    if ($LASTEXITCODE -ne 0) { Fail "  Role $role failed." }
    Write-Host "  $role -> $idName"
}
if (-not $needRoles.Count) { Write-Host "  nothing to add" }

Write-Host "`n== 6. Restart the function app so it picks up the doors and roles =="
az functionapp restart -n $app -g $rg --output none
if ($LASTEXITCODE -ne 0) { Fail "  Restart failed." }
Write-Host "  restarted. Roles can take a few minutes to apply. In 3 minutes run:   <repo>\infra\saga-check.ps1"
