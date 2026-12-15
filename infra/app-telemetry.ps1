# app-telemetry.ps1 - v1.0 (16 Oct 2026; decision 9i, option b - the request traces)
# v1.1 (21 Oct 2026, unit 48; Alex 07:50: "add traces"): the Workbench too (v5.41.4, its identity id-agents, as the host's), so
# alert-p95-workbench has traces to read. -Apply now leaves an app whose setting is already on as it is: no new revision for it.
# Switches the request traces of the visitor page (v0.6.11) and the agent host (v0.7.4) on or off. Both read ONE setting,
# APPLICATIONINSIGHTS_CONNECTION_STRING, through the shared module src/agents/app_telemetry.py; without it they send nothing.
# What leaves when on (the module's closed list, nothing else): per request the route template, status, duration and version;
# per question the time to answer, language, cache state and outcome; per assistant run its name, outcome, duration and Loupe's
# verdict. Never a question's words, an answer, a cookie, an address, a work's reference or an error message.
#   appi-museum-demo-frc            Application Insights (CAF abbreviation appi), France Central, workspace-based on the one Log
#                                   Analytics workspace log-museum-demo-frc - its retention applies; the operator workbook's
#                                   section 7 reads AppRequests / AppDependencies there. IP masking stays at its default (on).
#   appinsights-connection-string   the connection string as a Key Vault secret in kv-museum-demo-frc (written from the dev box: the
#                                   vault is private) - and on each app as a Key Vault REFERENCE read with the app's own identity
#                                   (id-visitor / id-agents): Key Vault Secrets User on that one secret, or a get policy if the vault
#                                   uses access policies. The value is never printed.
# Run from the repository root on the dev box (signed in; the vault is reachable only inside the VNet):
#   .\infra\app-telemetry.ps1 -Probe    read only (the default): what exists, what is missing, what each app has now
#   .\infra\app-telemetry.ps1 -Create   creates what is missing: the component, the secret, the two identities' read access
#   .\infra\app-telemetry.ps1 -Apply    puts the setting on both apps (a new revision each), then reads the page's /health
#   .\infra\app-telemetry.ps1 -Off      removes the setting from both apps (a new revision each); the component and the secret stay
# Order: deploy-visitor.ps1 and deploy-host.ps1 with v0.6.11 / v0.7.4 first - on the older images the setting does nothing - and,
# before that, on the dev box: pip install azure-monitor-opentelemetry==1.8.11, then the suites (test_app_telemetry.py part 2 runs
# against the real library). The deploy scripts keep the setting on every later run (they set only their own variables).
# Cost: about $0 a month at demonstration volume (a few MB a month in the workspace).
# Checked for this build (16 Oct 2026, not run): cli/azure/monitor/app-insights/component (create --workspace;
# extension application-insights) - cli/azure/resource (show: properties.ConnectionString, properties.DisableLocalAuth) - cli/azure/keyvault/secret (set) - cli/azure/containerapp/secret (set with
# keyvaultref:<uri>,identityref:<id>) - cli/azure/containerapp (update --set-env-vars / --remove-env-vars; secretref:) - the
# Key Vault Secrets User role (4633458b-17de-408a-b874-0445c86b69e6) at the scope of one secret.
# PowerShell 5.1 lessons kept: no 2>$null; every az call that changes something checks its exit code; existence by list, never by
# show; ${var} before a colon; one thing per line.

param([switch]$Probe, [switch]$Create, [switch]$Apply, [switch]$Off)

$ErrorActionPreference = "Stop"

$rg        = "rg-museum-demo"
$sub       = "00000000-0000-0000-0000-000000000000"
$location  = "francecentral"
$appi      = "appi-museum-demo-frc"
$law       = "/subscriptions/$sub/resourceGroups/$rg/providers/Microsoft.OperationalInsights/workspaces/log-museum-demo-frc"
$kv        = "kv-museum-demo-frc"
$secret    = "appinsights-connection-string"
$secretUri = "https://$kv.vault.azure.net/secrets/$secret"
$setting   = "APPLICATIONINSIGHTS_CONNECTION_STRING"
$apps      = @(
    @{ app = "ca-visitor-museum-demo-frc"; identity = "id-visitor-museum-demo-frc"; what = "the visitor page (v0.6.11)" },
    @{ app = "ca-agents-museum-demo-frc";  identity = "id-agents-museum-demo-frc";  what = "the agent host (v0.7.4)" },
    @{ app = "ca-workbench-museum-demo-frc"; identity = "id-agents-museum-demo-frc"; what = "the Workbench (v5.41.4)" }
)

function Fail($msg) { Write-Host $msg -ForegroundColor Red; exit 1 }

if (-not ($Create -or $Apply -or $Off)) { $Probe = $true }

Write-Host "== 0. Checks =="
$acct = az account show --query "{name:name, id:id}" -o json | ConvertFrom-Json
if ($acct.id -ne $sub) { Fail "Wrong subscription: $($acct.name). Run: az account set --subscription $sub" }
Write-Host "  subscription $($acct.name)"

Write-Host "== 1. What exists =="
$hasAppi = az resource list -g $rg --resource-type "Microsoft.Insights/components" --query "[?name=='$appi'].name" -o tsv
if ($LASTEXITCODE -ne 0) { Fail "  Could not list the resources of $rg." }
Write-Host ("  {0,-34} {1}" -f $appi, $(if ($hasAppi) { "exists (the gateway's logger writes to it too - row 6)" } else { "MISSING (-Create)" }))
$localAuthOff = ""
if ($hasAppi) {
    $localAuthOff = az resource show -g $rg -n $appi --resource-type "Microsoft.Insights/components" --query "properties.DisableLocalAuth" -o tsv
    if ($localAuthOff -eq "true") {
        Write-Host "  local authentication is OFF on ${appi}: a connection string alone is refused. The exporter then needs Entra ID -" -ForegroundColor Yellow
        Write-Host "  APPLICATIONINSIGHTS_AUTHENTICATION_STRING=Authorization=AAD;ClientId=<the app identity's client id> on each app and" -ForegroundColor Yellow
        Write-Host "  Monitoring Metrics Publisher on $appi for both identities. Not built here (NOTES.md); -Apply stops." -ForegroundColor Yellow
    }
}
$kvId = az keyvault list -g $rg --query "[?name=='$kv'].id | [0]" -o tsv
$kvRbac = az keyvault list -g $rg --query "[?name=='$kv'].properties.enableRbacAuthorization | [0]" -o tsv
if (-not $kvId) { Fail "  $kv not found in $rg." }
Write-Host ("  {0,-34} {1}" -f $kv, $(if ($kvRbac -eq "true") { "Azure RBAC" } else { "access policies" }))
$hasSecret = az keyvault secret list --vault-name $kv --query "[?name=='$secret'].name" -o tsv
if ($LASTEXITCODE -ne 0) { Write-Host "  (the vault's secrets could not be listed - run this on the dev box, inside the VNet)" -ForegroundColor Yellow }
Write-Host ("  {0,-34} {1}" -f "secret $secret", $(if ($hasSecret) { "exists (value not shown)" } else { "MISSING (-Create)" }))
foreach ($a in $apps) {
    $a.principal = az identity list -g $rg --query "[?name=='$($a.identity)'].principalId | [0]" -o tsv
    $a.identityId = az identity list -g $rg --query "[?name=='$($a.identity)'].id | [0]" -o tsv
    if (-not $a.principal) { Fail "  identity $($a.identity) not found in $rg." }
    $ref = az containerapp list -g $rg --query "[?name=='$($a.app)'] | [0].properties.template.containers[0].env[?name=='$setting'] | [0].secretRef" -o tsv
    if ($LASTEXITCODE -ne 0) { Fail "  Could not list the container apps in $rg." }
    $a.on = [bool]$ref
    Write-Host ("  {0,-34} {1}" -f $a.app, $(if ($a.on) { "telemetry ON (secretref:$ref)" } else { "telemetry off (no $setting)" }))
}
if ($Probe) {
    Write-Host ""
    Write-Host "Read only - nothing changed. Next: -Create (what is missing), then -Apply (after the v0.6.11 / v0.7.4 / Workbench v5.41.4 deploys)."
    exit 0
}

if ($Create) {
    Write-Host "== 2. Create what is missing =="
    if (-not $hasAppi) {
        az extension add --name application-insights --upgrade --only-show-errors --output none
        if ($LASTEXITCODE -ne 0) { Fail "  The Azure CLI extension application-insights could not be added - paste the error above." }
        az monitor app-insights component create --app $appi -g $rg -l $location --kind web --application-type web --workspace $law --output none
        if ($LASTEXITCODE -ne 0) { Fail "  Creating $appi failed - paste the error above." }
        Write-Host "  $appi created (workspace-based on log-museum-demo-frc)"
    }
    $cs = az resource show -g $rg -n $appi --resource-type "Microsoft.Insights/components" --query "properties.ConnectionString" -o tsv
    if ($LASTEXITCODE -ne 0 -or -not $cs) { Fail "  Could not read the connection string of $appi." }
    if (-not $hasSecret) {
        az keyvault secret set --vault-name $kv --name $secret --value $cs --output none
        if ($LASTEXITCODE -ne 0) { Fail "  Writing the secret failed (the vault is private: run this on the dev box) - paste the error above." }
        Write-Host "  secret $secret written (value not shown)"
    }
    $cs = $null
    foreach ($a in $apps) {
        if ($kvRbac -eq "true") {
            $scope = "$kvId/secrets/$secret"
            $has = az role assignment list --assignee $a.principal --scope $scope --role "Key Vault Secrets User" --query "[].id" -o tsv
            if (-not $has) {
                az role assignment create --assignee-object-id $a.principal --assignee-principal-type ServicePrincipal --role "Key Vault Secrets User" --scope $scope --output none
                if ($LASTEXITCODE -ne 0) { Fail "  The read role for $($a.identity) failed - paste the error above." }
            }
            Write-Host "  $($a.identity): Key Vault Secrets User on the one secret"
        } else {
            az keyvault set-policy --name $kv --object-id $a.principal --secret-permissions get --output none
            if ($LASTEXITCODE -ne 0) { Fail "  The get policy for $($a.identity) failed - paste the error above." }
            Write-Host "  $($a.identity): secret get policy"
        }
    }
}

if ($Apply) {
    Write-Host "== 3. The setting on each app (a Key Vault reference; a new revision for each app it changes) =="
    if ($localAuthOff -eq "true") { Fail "  Stopped: local authentication is off on $appi (see above) - nothing changed." }
    foreach ($a in $apps) {
        if ($a.on) { Write-Host "  $($a.what): already on - unchanged"; continue }
        az containerapp secret set -n $a.app -g $rg --secrets "${secret}=keyvaultref:${secretUri},identityref:$($a.identityId)" --output none
        if ($LASTEXITCODE -ne 0) { Fail "  The Key Vault reference on $($a.app) failed (did -Create run? does $($a.identity) read the secret?) - paste the error above." }
        az containerapp update -n $a.app -g $rg --set-env-vars "${setting}=secretref:${secret}" --output none
        if ($LASTEXITCODE -ne 0) { Fail "  Setting $setting on $($a.app) failed - paste the error above." }
        Write-Host "  $($a.what): $setting = secretref:$secret"
    }
}

if ($Off) {
    Write-Host "== 3. Off: the setting removed from both apps (a new revision each; the component and the secret stay) =="
    foreach ($a in $apps) {
        if (-not $a.on) { Write-Host "  $($a.app): already off"; continue }
        az containerapp update -n $a.app -g $rg --remove-env-vars $setting --output none
        if ($LASTEXITCODE -ne 0) { Fail "  Removing $setting from $($a.app) failed - paste the error above." }
        Write-Host "  $($a.what): telemetry off"
    }
}

if ($Apply -or $Off) {
    Write-Host "== 4. Check (want: the page's version visitor-v0.6.11 and telemetry 'on' after -Apply, 'off (no connection string)' after -Off) =="
    Start-Sleep -Seconds 45
    $fqdn = az containerapp show -n $apps[0].app -g $rg --query "properties.configuration.ingress.fqdn" -o tsv
    try {
        $h = Invoke-RestMethod -Uri "https://$fqdn/health" -TimeoutSec 30
        Write-Host "  page: $($h.version) - telemetry $($h.telemetry.state) (sent $($h.telemetry.sent), dropped $($h.telemetry.dropped), failed $($h.telemetry.failed))"
        if (-not $h.telemetry) { Write-Host "  this page predates v0.6.11 - the setting does nothing until deploy-visitor.ps1 runs with v0.6.11" -ForegroundColor Yellow }
    } catch {
        Write-Host "  /health did not answer yet - the new revision may still be starting; run -Probe in a minute" -ForegroundColor Yellow
    }
    Write-Host "  host: the start-up line ends with 'telemetry on' -"
    Write-Host "    az containerapp logs show -n $($apps[1].app) -g $rg --tail 50 --format text"
    Write-Host "  traces: the operator workbook, section 7 (a few minutes after the first questions)"
}
