# github-whatif-identity.ps1 - unit 25 (G-14), 16 Oct 2026. The identity that GitHub's what-if job signs in as, by OIDC: no secret
# exists anywhere. It can READ the subscription and plan a deployment (Reader + a custom role holding Microsoft.Resources/deployments/*);
# it can change nothing. Read-only unless -Apply. Run on the dev box, signed in (az login) to the subscription that will hold production.
#   powershell -ExecutionPolicy Bypass -File github-whatif-identity.ps1            (read-only: what exists, what -Apply would do)
#   powershell -ExecutionPolicy Bypass -File github-whatif-identity.ps1 -Apply     (creates what is missing; safe to run twice)
param([string]$Repo = "<owner>/<repo>", [string]$Environment = "prod-whatif", [string]$Name = "gh-museum-whatif", [switch]$Apply)
$ErrorActionPreference = 'Stop'
function Az-Out {
    # Windows PowerShell 5.1 turns a native command's stderr (az prints warnings there) into a terminating error under 'Stop';
    # inside this function the preference is 'Continue', and the exit code decides.
    $ErrorActionPreference = 'Continue'
    $o = & az @args 2>$null
    if ($LASTEXITCODE -ne 0) { return $null }
    return $o
}

$sub = Az-Out account show --query id -o tsv
if (-not $sub) { throw "Not signed in. Run az login, then this again." }
$tenant = Az-Out account show --query tenantId -o tsv
$subject = "repo:${Repo}:environment:${Environment}"
$roleName = "Museum what-if planner"
Write-Host "Subscription $sub, tenant $tenant"
Write-Host "GitHub subject: $subject"

$appId = Az-Out ad app list --display-name $Name --query "[0].appId" -o tsv
$roleId = Az-Out role definition list --name $roleName --scope "/subscriptions/$sub" --query "[0].name" -o tsv
Write-Host ("App registration '{0}': {1}" -f $Name, $(if ($appId) { $appId } else { "(missing)" }))
Write-Host ("Custom role '{0}': {1}" -f $roleName, $(if ($roleId) { "present" } else { "(missing)" }))
if (-not $Apply) { Write-Host "Read-only run. Add -Apply to create what is missing."; exit 0 }

if (-not $appId) {
    $appId = Az-Out ad app create --display-name $Name --query appId -o tsv
    if (-not $appId) { throw "Could not create the app registration (is app registration allowed for you in this tenant?)." }
    Write-Host "Created the app registration: $appId"
}
$spId = Az-Out ad sp show --id $appId --query id -o tsv
if (-not $spId) { $spId = Az-Out ad sp create --id $appId --query id -o tsv }
if (-not $spId) { throw "Could not create the service principal for $appId." }

$fic = Az-Out ad app federated-credential list --id $appId --query "[?subject=='$subject'].name | [0]" -o tsv
if (-not $fic) {
    $tmp = Join-Path $env:TEMP "fic-$Name.json"
    @{ name = "github-$Environment"; issuer = "https://token.actions.githubusercontent.com"; subject = $subject; audiences = @("api://AzureADTokenExchange") } |
        ConvertTo-Json | Set-Content -Path $tmp -Encoding ASCII
    if (-not (Az-Out ad app federated-credential create --id $appId --parameters "@$tmp")) { throw "Could not add the federated credential." }
    Write-Host "Added the federated credential for $subject"
}

if (-not $roleId) {
    $tmp = Join-Path $env:TEMP "role-$Name.json"
    @{ Name = $roleName; IsCustom = $true; Description = "Plan (what-if) deployments of the museum's production templates; changes nothing by itself."
       Actions = @("Microsoft.Resources/deployments/*"); NotActions = @(); AssignableScopes = @("/subscriptions/$sub") } |
        ConvertTo-Json | Set-Content -Path $tmp -Encoding ASCII
    if (-not (Az-Out role definition create --role-definition "@$tmp")) { throw "Could not create the custom role (needs Owner or User Access Administrator)." }
    Write-Host "Created the custom role '$roleName'"
}
foreach ($r in @("Reader", $roleName)) {
    $has = Az-Out role assignment list --assignee $spId --role $r --scope "/subscriptions/$sub" --query "[0].id" -o tsv
    if (-not $has) {
        if (-not (Az-Out role assignment create --assignee-object-id $spId --assignee-principal-type ServicePrincipal --role $r --scope "/subscriptions/$sub")) {
            throw "Could not assign '$r' (a new custom role can take a minute to appear: run -Apply again)."
        }
        Write-Host "Assigned '$r' on the subscription"
    }
}
Write-Host ""
Write-Host "Set these three repository VARIABLES on GitHub (Settings > Secrets and variables > Actions > Variables), not secrets:"
Write-Host "  AZURE_CLIENT_ID       = $appId"
Write-Host "  AZURE_TENANT_ID       = $tenant"
Write-Host "  AZURE_SUBSCRIPTION_ID = $sub"
Write-Host "Then create the environment '$Environment' (Settings > Environments) with yourself as the required reviewer."
