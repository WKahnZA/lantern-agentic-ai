# deploy-saga.ps1 - v1.1
# Deploys the publishing sequence (src/functions - Durable Functions, Python 3.12) to func-saga-museum-demo-frc and sets its
# settings. The sequence is the ONLY writer of Published / Unpublished (ADR-004, ADR-013). Run from the repo root on the dev box
# (Core Tools are installed there; the 23 Sept hello/health deployment used the same path):   .\infra\deploy-saga.ps1
# Safe to run again: settings are set idempotently; every publish is a new deployment (remote build).
# Identity: id-saga - Cosmos Data Contributor, Search Index Data Contributor on PUBLIC,
# Cognitive Services OpenAI User (embeddings) - all assigned by role-assignments.ps1 on 23 Sept.
# No "2>$null" anywhere (PowerShell 5.1 + Stop turns a redirected error into a crash - lesson of 2 Oct).

$ErrorActionPreference = "Stop"

$app      = "func-saga-museum-demo-frc"
$rg       = "rg-museum-demo"
$sub      = "00000000-0000-0000-0000-000000000000"
$idSaga   = "/subscriptions/$sub/resourceGroups/$rg/providers/Microsoft.ManagedIdentity/userAssignedIdentities/id-saga-museum-demo-frc"
$clientId = "00000000-0000-0000-0000-000000000016"
$fqdn     = "func-saga-museum-demo-frc-efc9ftdsdsdwc7fh.francecentral-01.azurewebsites.net"
$root     = Split-Path $PSScriptRoot -Parent
$src      = Join-Path $root "src\functions"

function Fail($msg) { Write-Host $msg -ForegroundColor Red; exit 1 }

Write-Host "== 0. Checks =="
$acct = az account show --query "{name:name, id:id}" -o json | ConvertFrom-Json
if ($acct.id -ne $sub) { Fail "Wrong subscription: $($acct.name). Run: az account set --subscription $sub" }
foreach ($f in @("function_app.py", "publishing.py", "requirements.txt", "host.json")) {
    if (-not (Test-Path (Join-Path $src $f))) { Fail "Missing src\functions\$f - run git pull first" }
}
$funcVersion = func --version
if ($LASTEXITCODE -ne 0) { Fail "Azure Functions Core Tools (func) not found - install from https://aka.ms/azfunc-install" }
Write-Host "  subscription $($acct.name); Core Tools $funcVersion; source $src"

Write-Host "== 1. Identity: id-saga must be attached (it was, on 23 Sept) =="
# v1.1 (5 Oct): attaching an identity that is already attached makes az send it twice ("duplicate JSON property names",
# first run 5 Oct 08:35) - so look first, attach only when missing. Resource ids are compared case-insensitively.
$raw = az functionapp identity show -n $app -g $rg -o json
if ($LASTEXITCODE -ne 0) { Fail "  Could not read the function app's identities." }
$names = @()
if ($raw) {
    $idj = ($raw -join "") | ConvertFrom-Json
    if ($idj.userAssignedIdentities) { $names = @($idj.userAssignedIdentities.PSObject.Properties.Name) }
}
if ($names | Where-Object { $_.ToLower() -eq $idSaga.ToLower() }) {
    Write-Host "  already attached"
} else {
    az functionapp identity assign -n $app -g $rg --identities $idSaga --output none
    if ($LASTEXITCODE -ne 0) { Fail "  Could not attach id-saga." }
    Write-Host "  attached"
}

Write-Host "== 2. Settings (the sequence reads the store and writes the PUBLIC index as id-saga) =="
az functionapp config appsettings set -n $app -g $rg --output none --settings `
    "AZURE_CLIENT_ID=$clientId" `
    "COSMOS_ENDPOINT=https://cosmos-museum-demo-frc.documents.azure.com:443/" `
    "SEARCH_PUBLIC_ENDPOINT=https://srch-museum-public-frc.search.windows.net" `
    "SEARCH_PUBLIC_INDEX=museum-public" `
    "AZURE_OPENAI_ENDPOINT=https://aif-museum-demo.openai.azure.com/" `
    "AZURE_OPENAI_EMBEDDING_DEPLOYMENT=text-embedding-3-large" `
    "PUBLISH_POLL_SECONDS=30"
if ($LASTEXITCODE -ne 0) { Fail "  Settings failed." }
Write-Host "  ok"

Write-Host "== 3. Publish the code (remote build, about 2 minutes) =="
Push-Location $src
func azure functionapp publish $app --python
$rc = $LASTEXITCODE
Pop-Location
if ($rc -ne 0) { Fail "  Publish failed - read the output above. Usual causes: a package that would not install (requirements.txt), or the deployment storage identity." }
Write-Host "  published"

Write-Host "== 4. Health (the version line proves the new code is running) =="
$ok = $false
for ($i = 0; $i -lt 8 -and -not $ok; $i++) {
    try {
        $h = Invoke-RestMethod -Uri "https://$fqdn/api/health" -TimeoutSec 20
        Write-Host ("  " + ($h | ConvertTo-Json -Compress))
        $ok = $true
    } catch { Start-Sleep -Seconds 15 }
}
if (-not $ok) { Write-Host "  /api/health not answering yet - give it a minute, then: Invoke-RestMethod https://$fqdn/api/health" -ForegroundColor Yellow }

Write-Host ""
Write-Host "Prove it: as Margaux, validate an object whose rights are clear (public domain). Within 30-60 s the register shows 'Published'"
Write-Host "and the public index goes from 0 to 1:   python data\public_index_check.py --count"
Write-Host "Watch:  az webapp log tail -n $app -g $rg"
Write-Host "Boundary test (M9, zero leaks):   python data\public_index_check.py --verify"
