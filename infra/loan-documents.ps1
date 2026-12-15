# loan-documents.ps1 - unit 48 (20 Oct 2026). The demonstration's one step for the signed loan and partnership agreements
# (Workbench v5.41.3, docs/loan-agreements.md): the private container 'documents' in the demo's storage account, and Storage Blob Data
# Contributor for the Workbench's identity (id-agents) on that container. Idempotent: run again, it changes nothing.
# Production does not use this script: infra/bicep/modules/documents.bicep gives the agreements an account of their own.
# No malware scan in the demonstration, by design (Defender for Storage is not on the demo subscription); documented, not tested.
# Dev box or laptop (az login), in <repo>\infra:
#   powershell -ExecutionPolicy Bypass -File loan-documents.ps1            read-only: what is there, and what -Apply would do
#   powershell -ExecutionPolicy Bypass -File loan-documents.ps1 -Apply     creates what is missing, then reads it all back
# Everything goes through Azure Resource Manager (container-rm, role assignments), so the account's closed network does not matter.
param([switch]$Apply)
$ErrorActionPreference = "Stop"
$sub = "00000000-0000-0000-0000-000000000000"; $rg = "rg-museum-demo"; $acct = "stmuseumdemo002"; $cont = "documents"
$idName = "id-agents-museum-demo-frc"; $roleName = "Storage Blob Data Contributor"

function Fail([string]$msg) { Write-Host $msg -ForegroundColor Red; exit 1 }

$current = az account show --query id -o tsv
if ($LASTEXITCODE -ne 0) { Fail "az is not signed in: run az login, then this again" }
if ($current -ne $sub) { Fail ("the active subscription is {0}: run az account set --subscription {1}, then this again" -f $current, $sub) }

$acctId = az storage account show -n $acct -g $rg --query id -o tsv
if ($LASTEXITCODE -ne 0 -or -not $acctId) { Fail ("storage account {0} not found in {1}" -f $acct, $rg) }
$sharedKey = az storage account show -n $acct -g $rg --query allowSharedKeyAccess -o tsv
$principal = az identity show -n $idName -g $rg --query principalId -o tsv
if ($LASTEXITCODE -ne 0 -or -not $principal) { Fail ("identity {0} not found in {1}" -f $idName, $rg) }
$scope = "$acctId/blobServices/default/containers/$cont"

function Read-State {
    $ex = az storage container-rm exists --storage-account $acct -g $rg -n $cont --query exists -o tsv
    if ($LASTEXITCODE -ne 0) { Fail "could not read the container (container-rm exists)" }
    $pub = ""
    if ($ex -eq "true") { $pub = az storage container-rm show --storage-account $acct -g $rg -n $cont --query publicAccess -o tsv }
    $onCont = az role assignment list --assignee $principal --scope $scope --query "[?roleDefinitionName=='$roleName'] | length(@)" -o tsv
    $onAcct = az role assignment list --assignee $principal --scope $acctId --query "[?roleDefinitionName=='$roleName' && scope=='$acctId'] | length(@)" -o tsv
    return @{ Exists = ($ex -eq "true"); Public = $pub; OnContainer = [int]$onCont; OnAccount = [int]$onAcct }
}

function Show-State($st) {
    Write-Host ("container {0}/{1}       : {2}" -f $acct, $cont, $(if ($st.Exists) { "present, public access " + $st.Public } else { "missing" }))
    Write-Host ("{0} on the container : {1} x{2}" -f $idName, $roleName, $st.OnContainer)
    Write-Host ("{0} on the account   : {1} x{2} (since v6, 4 Oct 2026, for the photographs)" -f $idName, $roleName, $st.OnAccount)
    Write-Host ("shared keys on the account      : {0} (the Workbench uses its identity only; production turns them off)" -f $sharedKey)
}

$before = Read-State
Show-State $before
if ($before.Exists -and $before.Public -ne "None") { Fail ("the container exists with public access {0}: set it to off in the portal, then this again" -f $before.Public) }
$todo = @()
if (-not $before.Exists) { $todo += "create the container $cont (public access off)" }
if ($before.OnContainer -lt 1) { $todo += "give $idName $roleName on the container" }
if ($todo.Count -eq 0) { Write-Host "Nothing to do: the container and the role are in place." -ForegroundColor Green; exit 0 }
if (-not $Apply) {
    Write-Host ("Read-only. -Apply would: {0}." -f ($todo -join "; ")) -ForegroundColor Yellow
    exit 0
}

if (-not $before.Exists) {
    az storage container-rm create --storage-account $acct -g $rg -n $cont --public-access off --output none
    if ($LASTEXITCODE -ne 0) { Fail "the container was not created - nothing else changed" }
}
if ($before.OnContainer -lt 1) {
    az role assignment create --assignee-object-id $principal --assignee-principal-type ServicePrincipal --role $roleName --scope $scope --output none
    if ($LASTEXITCODE -ne 0) { Fail "the role was not given - the container is in place; run this again" }
}

$after = Read-State
Show-State $after
if (-not $after.Exists -or $after.Public -ne "None" -or $after.OnContainer -lt 1) { Fail "read back: not as expected - see above" }
Write-Host "DOCUMENTS OK: the container is private and the Workbench's identity may write and read it." -ForegroundColor Green
