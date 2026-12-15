<#
visitor-counts.ps1 - v1.0 (12 Oct 2026) - the museum board's visitor box reads the guide's own numbers.

Run on the LAPTOP, in the REPO folder:
  .\infra\visitor-counts.ps1           read-only: what is in place and what is missing (changes nothing)
  .\infra\visitor-counts.ps1 -Apply    grants the reading role and sets the Workbench setting (a new revision)
  .\infra\visitor-counts.ps1 -Remove   takes both away again

The two pieces:
  1. The role "Log Analytics Data Reader" (query and read on ONE workspace - the least role that works; checked on
     Microsoft Learn on 12 Oct and resolved by name here before anything is granted: the script stops if the name is
     unknown) for the Workbench's identity id-agents-museum-demo-frc, on the log workspace log-museum-demo-frc only.
  2. The setting VISITOR_LOG_WORKSPACE_ID (the workspace ID) on ca-workbench-museum-demo-frc. Workbench v5.26 reads
     the guide's journal with it, at most every five minutes; its /health page then says "visitor_counts": "on".
Names checked against docs/environment.md on 12 Oct. PowerShell 5.1 lessons kept: no 2>$null; every exit code read.
#>
param([switch]$Apply, [switch]$Remove)

$rg = "rg-museum-demo"
$role = "Log Analytics Data Reader"
$identity = "id-agents-museum-demo-frc"
$workspace = "log-museum-demo-frc"
$app = "ca-workbench-museum-demo-frc"
$setting = "VISITOR_LOG_WORKSPACE_ID"

function Stop-Here([string]$msg) {
    Write-Host "  STOP: $msg" -ForegroundColor Red
    exit 1
}

if ($Apply -and $Remove) { Stop-Here "choose -Apply or -Remove, not both" }
if ($Apply) { $mode = "APPLY" } elseif ($Remove) { $mode = "REMOVE" } else { $mode = "READ-ONLY - nothing is changed" }
Write-Host "== Visitor counts on the museum board - $mode =="

# 0. signed in
$sub = az account show --query name -o tsv
if ($LASTEXITCODE -ne 0 -or -not $sub) { Stop-Here "not signed in to Azure - run az login, then this script again" }
Write-Host "  subscription:  $sub"

# 1. the role, resolved by name before anything else
$found = az role definition list --name $role --query "[].roleName" -o tsv
if ($LASTEXITCODE -ne 0) { Stop-Here "could not read the role definitions" }
if ("$found".Trim() -ne $role) { Stop-Here "the role '$role' is not known in this tenant - nothing was changed" }
Write-Host "  role:          $role (found)"

# 2. the Workbench's identity
$oid = az identity show -g $rg -n $identity --query principalId -o tsv
if ($LASTEXITCODE -ne 0 -or -not $oid) { Stop-Here "the identity $identity was not found in $rg" }
$oid = "$oid".Trim()
Write-Host "  identity:      $identity  (principal $oid)"

# 3. the log workspace
$scope = az monitor log-analytics workspace show -g $rg -n $workspace --query id -o tsv
if ($LASTEXITCODE -ne 0 -or -not $scope) { Stop-Here "the workspace $workspace was not found in $rg" }
$scope = "$scope".Trim()
$wsId = az monitor log-analytics workspace show -g $rg -n $workspace --query customerId -o tsv
if ($LASTEXITCODE -ne 0 -or -not $wsId) { Stop-Here "could not read the workspace ID of $workspace" }
$wsId = "$wsId".Trim()
Write-Host "  workspace:     $workspace  (workspace ID $wsId)"

# 4. is the role already granted on that workspace?
$q = "[?principalId=='$oid' && roleDefinitionName=='$role'].id"
$assignments = @(az role assignment list --scope $scope --query $q -o tsv)
if ($LASTEXITCODE -ne 0) { Stop-Here "could not list the role assignments on the workspace" }
$assignments = @($assignments | Where-Object { "$_".Trim() -ne "" })
$hasRole = $assignments.Count -gt 0
if ($hasRole) { $roleState = "granted" } else { $roleState = "MISSING" }
Write-Host "  role on the workspace:  $roleState"

# 5. is the setting already on the Workbench?
$envJson = az containerapp show -n $app -g $rg --query "properties.template.containers[0].env" -o json
if ($LASTEXITCODE -ne 0) { Stop-Here "could not read the container app $app" }
$envList = ($envJson -join "`n") | ConvertFrom-Json
$current = ""
if ($envList) {
    $hit = $envList | Where-Object { $_.name -eq $setting } | Select-Object -First 1
    if ($hit) { $current = "$($hit.value)" }
}
$hasSetting = ($current -eq $wsId)
if ($hasSetting) { $setState = "set" } elseif ($current) { $setState = "set to ANOTHER value: $current" } else { $setState = "MISSING" }
Write-Host "  setting $setting on the Workbench:  $setState"

# 6. the changes
if ($Apply) {
    if (-not $hasRole) {
        az role assignment create --assignee-object-id $oid --assignee-principal-type ServicePrincipal --role $role --scope $scope -o none
        if ($LASTEXITCODE -ne 0) { Stop-Here "the role assignment failed - nothing else was changed" }
        Write-Host "  role granted (it can take up to five minutes to apply)" -ForegroundColor Green
    } else {
        Write-Host "  role already granted - nothing to do"
    }
    if (-not $hasSetting) {
        az containerapp update -n $app -g $rg --set-env-vars "$setting=$wsId" -o none
        if ($LASTEXITCODE -ne 0) { Stop-Here "the setting failed - the role stays granted; run -Apply again" }
        Write-Host "  setting applied - a new Workbench revision is starting (about a minute)" -ForegroundColor Green
    } else {
        Write-Host "  setting already in place - nothing to do"
    }
}
if ($Remove) {
    if ($current) {
        az containerapp update -n $app -g $rg --remove-env-vars $setting -o none
        if ($LASTEXITCODE -ne 0) { Stop-Here "removing the setting failed" }
        Write-Host "  setting removed - a new Workbench revision is starting" -ForegroundColor Green
    } else {
        Write-Host "  no setting to remove"
    }
    foreach ($id in $assignments) {
        $aid = "$id".Trim()
        az role assignment delete --ids $aid
        if ($LASTEXITCODE -ne 0) { Stop-Here "removing the role failed" }
        Write-Host "  role removed" -ForegroundColor Green
    }
}

# 7. what the Workbench says about itself
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$fqdn = az containerapp show -n $app -g $rg --query properties.configuration.ingress.fqdn -o tsv
if ($LASTEXITCODE -eq 0 -and $fqdn) {
    try {
        $h = Invoke-RestMethod -Uri ("https://" + "$fqdn".Trim() + "/health") -TimeoutSec 30
        $ver = "$($h.version)".Split(" ")[0]
        if ($h.visitor_counts) { $vc = $h.visitor_counts } else { $vc = "not reported (the Workbench is older than v5.26 - deploy it first)" }
        Write-Host "  Workbench /health:  version $ver - visitor_counts $vc"
    } catch {
        Write-Host "  Workbench /health did not answer yet: $($_.Exception.Message)" -ForegroundColor Yellow
    }
}

# 8. next
Write-Host "== Next =="
if ($Apply) {
    Write-Host "  wait five minutes, then run this script again without -Apply: both lines should say granted / set,"
    Write-Host "  /health should say visitor_counts on, and Dashboards shows four numbers in the visitor box."
} elseif ($Remove) {
    Write-Host "  the visitor box shows its sentence again after the new revision starts."
} elseif ($hasRole -and $hasSetting) {
    Write-Host "  everything is in place - open Dashboards: the visitor box shows the guide's numbers." -ForegroundColor Green
} else {
    Write-Host "  something is missing - run:  .\infra\visitor-counts.ps1 -Apply" -ForegroundColor Yellow
}
