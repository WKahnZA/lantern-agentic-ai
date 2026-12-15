# entra-app.ps1 - unit 23 (16 Oct 2026). The PRODUCTION Workbench app registration (staff sign-in), for the museum's tenant: the app
# roles the code reads (the 'roles' claim, never a display name), the two sign-in return addresses (the platform's built-in
# authentication and the Workbench's own), and an identifier URI. Tenant objects are not Azure resources, so this is a script, not
# Bicep. Dry run by default; -Apply creates or updates. Assigning people to roles, and the Conditional Access policy that demands
# MFA for this app, are the museum's identity team's steps (README section 5).
# NOT for the demo: the demo keeps its simulated sign-in (Alex, 16 Oct 19:21).
#   powershell -ExecutionPolicy Bypass -File entra-app.ps1 -WorkbenchHost <host>            dry run: prints what it would do
#   powershell -ExecutionPolicy Bypass -File entra-app.ps1 -WorkbenchHost <host> -Apply     creates or updates the registration
# 21 Oct 2026: <host> is the Workbench's PRIVATE name - main.bicep's workbenchHost output. Staff never come through Front Door, so
#   the sign-in returns to that name, reached from the museum's network. Run it again after a deployment that changes the name.
param(
    [Parameter(Mandatory = $true)][string]$WorkbenchHost,
    [string]$DisplayName = "MNAR Workbench (production)",
    [switch]$Apply
)
$ErrorActionPreference = "Stop"
$roles = @(
    @{ v = "Curator";              d = "Curator";              m = "Validate proposals and publish" },
    @{ v = "HeadOfCollections";    d = "Head of Collections";  m = "Approve attribution changes (four eyes); trust or switch off a research source" },
    @{ v = "RightsOfficer";        d = "Rights Officer";       m = "Determine rights; block publication; issue licences" },
    @{ v = "DocumentationOfficer"; d = "Documentation Officer"; m = "Propose and edit; never publish" },
    @{ v = "VisitorServices";      d = "Visitor Services";     m = "Write and validate practical information" },
    @{ v = "Admin";                d = "Admin";                m = "Configuration" }
)
$appRoles = @()
foreach ($r in $roles) {
    $appRoles += [ordered]@{ allowedMemberTypes = @("User"); description = $r.m; displayName = $r.d; isEnabled = $true; value = $r.v; id = [guid]::NewGuid().ToString() }
}
$redirects = @("https://$WorkbenchHost/.auth/login/aad/callback", "https://$WorkbenchHost/auth/callback")
Write-Host "Registration : $DisplayName (single tenant)"
Write-Host "App roles    : $(($roles | ForEach-Object { $_.v }) -join ', ')"
Write-Host "Return URLs  : $($redirects -join '  ')"
$existing = az ad app list --display-name "$DisplayName" --query "[0].appId" -o tsv
if (-not $Apply) { Write-Host ("DRY RUN - {0}. Nothing changed." -f ($(if ($existing) { "would update $existing" } else { "would create it" }))) -ForegroundColor Yellow; exit 0 }
$tmp = Join-Path $env:TEMP "mnar-app-roles.json"
if ($existing) {
    # keep the role ids already issued (people's assignments hang on them); add only missing values
    $have = az ad app show --id $existing --query "appRoles" -o json | ConvertFrom-Json
    foreach ($ar in $appRoles) { $old = $have | Where-Object { $_.value -eq $ar.value }; if ($old) { $ar.id = $old.id } }
}
[System.IO.File]::WriteAllText($tmp, ($appRoles | ConvertTo-Json -Depth 4), (New-Object System.Text.UTF8Encoding $false))
if (-not $existing) {
    $existing = az ad app create --display-name "$DisplayName" --sign-in-audience AzureADMyOrg --web-redirect-uris $redirects[0] $redirects[1] --enable-id-token-issuance true --query appId -o tsv
    if ($LASTEXITCODE -ne 0) { exit 1 }
}
az ad app update --id $existing --app-roles "@$tmp" --web-redirect-uris $redirects[0] $redirects[1] --identifier-uris "api://$existing"
if ($LASTEXITCODE -ne 0) { exit 1 }
Write-Host "DONE: $DisplayName = $existing. Next: MUSEUM_WORKBENCH_CLIENT_ID = $existing; a client secret into Key Vault as workbench-client-secret (README 5)." -ForegroundColor Green
