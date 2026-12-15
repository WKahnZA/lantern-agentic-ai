# deploy-host.ps1 - v1.2
# Builds the agent-host image in Azure (no Docker on the machine) and creates or updates the container app
# ca-agents-museum-demo-frc in the same environment as the Workbench. The host runs `host.py --listen`: every
# AssistantsRequested gets Folio -> Loupe -> Cachet within seconds, without a person pressing anything.
# Identity: id-agents (user-assigned) - Cosmos DB Built-in Data Contributor already assigned (D-05); pulls the image by identity.
# The model goes through the gateway: APIM_GATEWAY_URL + the workbench-agents key read from Key Vault as a secret reference.
# If the gateway hop fails for any reason the host falls back to the direct call by identity (folio_v0.py v0.2.1) - the object
# still fills in; the gateway problem shows as one line in the logs.
# Safe to run again: new image tag, new revision each time. First run creates the app in the same three steps that built the
# Workbench (create -> secret from Key Vault -> environment variables), because that sequence is proven in this subscription.
# Run from the repo root on either machine (laptop REPO folder or dev box).\infra\deploy-host.ps1
# STOP the dev-box listener (Ctrl+C) before the container runs - two listeners would both answer the same object.
# v1.2: no "2>$null" anywhere - in Windows PowerShell 5.1 a redirected error line from az becomes a crash under strict mode
# Existence is checked with `list` (never errors); every az call checks its exit code.

$ErrorActionPreference = "Stop"

$app      = "ca-agents-museum-demo-frc"
$rg       = "rg-museum-demo"
$sub      = "00000000-0000-0000-0000-000000000000"
$registry = "ca34282e1a3facr"
$image    = "ca-agents-museum-demo-frc"
$env      = "cae-museum-demo-frc"
$identity = "/subscriptions/$sub/resourceGroups/$rg/providers/Microsoft.ManagedIdentity/userAssignedIdentities/id-agents-museum-demo-frc"
$clientId = "00000000-0000-0000-0000-000000000014"
$kvSecret = "https://kv-museum-demo-frc.vault.azure.net/secrets/apim-subscription-key"
$gateway  = "https://apim2-museum-demo-frc.azure-api.net"
$root     = Split-Path $PSScriptRoot -Parent

function Fail($msg) { Write-Host $msg -ForegroundColor Red; exit 1 }

Write-Host "== 0. Checks =="
$acct = az account show --query "{name:name, id:id}" -o json | ConvertFrom-Json
if ($acct.id -ne $sub) { Fail "Wrong subscription: $($acct.name). Run: az account set --subscription $sub" }
foreach ($f in @("src\agents\host.py", "src\agents\folio_v0.py", "src\agents\cachet_v0.py", "src\agents\licensing.py", "src\agents\requirements-host.txt", "src\agents\Dockerfile", "data\load_events.py", "data\fixtures\licence-rate-card.json", ".dockerignore")) {
    if (-not (Test-Path (Join-Path $root $f))) { Fail "Missing $f - run git pull / sync first" }
}
Write-Host "  subscription $($acct.name); repo $root"
if (-not (Test-Path (Join-Path $root "data\curated\images_open_licence.json"))) { Write-Host "  note: data\curated\images_open_licence.json is absent - the image builds without it; the host reads photograph licences from the ledger (attach_open_licences.py)" -ForegroundColor Yellow }

$tag = Get-Date -Format "yyyyMMdd-HHmmss"
Write-Host "== 1. Build the image in Azure: ${image}:$tag (2-3 minutes - the agent framework is large) =="
az acr build --registry $registry --image "${image}:$tag" --file (Join-Path $root "src\agents\Dockerfile") $root --output none
if ($LASTEXITCODE -ne 0) { Fail "  The image build failed - read the build log above (the usual cause is a package that would not install). Nothing was deployed." }
Write-Host "  built"

$exists = az containerapp list -g $rg --query "[?name=='$app'].name" -o tsv
if ($LASTEXITCODE -ne 0) { Fail "  Could not list the container apps in $rg." }
if (-not $exists) {
    Write-Host "== 2a. Create the container app (first time) - identity, image by identity, no ingress, always one replica =="
    az containerapp create -n $app -g $rg --environment $env `
        --image "$registry.azurecr.io/${image}:$tag" --registry-server "$registry.azurecr.io" --registry-identity $identity `
        --user-assigned $identity --min-replicas 1 --max-replicas 1 --cpu 0.5 --memory 1.0Gi `
        --env-vars "AZURE_CLIENT_ID=$clientId" "AZURE_OPENAI_CHAT_DEPLOYMENT_NAME=gpt-5.4" `
        --output none
    if ($LASTEXITCODE -ne 0) { Fail "  Create failed - paste the error above." }
    Write-Host "  created - the host is already running, direct to the model by identity"
    Write-Host "== 2b. Secret: the gateway key as a Key Vault reference read with id-agents =="
    az containerapp secret set -n $app -g $rg --secrets "apim-key=keyvaultref:$kvSecret,identityref:$identity" --output none
    if ($LASTEXITCODE -ne 0) {
        Write-Host "  The Key Vault step failed - the host still works (direct to the model). Paste the error above; the gateway is a follow-up." -ForegroundColor Yellow
    } else {
        Write-Host "  ok"
        Write-Host "== 2c. Environment variables for the gateway (new revision) =="
        az containerapp update -n $app -g $rg --set-env-vars "APIM_GATEWAY_URL=$gateway" "APIM_SUBSCRIPTION_KEY=secretref:apim-key" --output none
        if ($LASTEXITCODE -ne 0) { Write-Host "  Setting the gateway variables failed - the host still works (direct to the model). Paste the error above." -ForegroundColor Yellow }
        else { Write-Host "  ok - the model now goes through the gateway" }
    }
} else {
    Write-Host "== 2. Roll the container app to the new image (new revision) =="
    az containerapp update -n $app -g $rg --image "$registry.azurecr.io/${image}:$tag" --output none
    if ($LASTEXITCODE -ne 0) { Fail "  Update failed - paste the error above." }
    Write-Host "  updated"
}

Write-Host "== 3. Revisions (newest first; want Succeeded / Running on the top row) =="
Start-Sleep -Seconds 20
az containerapp revision list -n $app -g $rg `
    --query "reverse(sort_by([].{revision:name, created:properties.createdTime, provisioning:properties.provisioningState, running:properties.runningState}, &created))" -o table

Write-Host "== 4. Logs (want the version line and 'listening every 10 s') =="
Start-Sleep -Seconds 20
az containerapp logs show -n $app -g $rg --tail 20 --format text
if ($LASTEXITCODE -ne 0) { Write-Host "  No logs yet - the container may still be starting. In a minute, run the Watch line below." -ForegroundColor Yellow }
Write-Host ""
Write-Host "Prove it: in the Workbench, as Samir, + New object -> Save. Within ~30 s the object page fills by itself (refresh)."
Write-Host "Watch the host live:   az containerapp logs show -n $app -g $rg --follow --format text"
Write-Host "Settings as stored:    az containerapp show -n $app -g $rg --query `"properties.template.containers[0].env[].{name:name, value:value, secret:secretRef}`" -o table"
