# deploy-workbench.ps1 - v1 (28 Sept 2026)
# v1.1 (16 Oct 2026, Workbench v5.36 - the licence invoice): the rate card travels in the image (its invoicing block holds the terms every
# licence invoice carries), and the script stops unless the app is pinned to ONE replica (invoice numbers; decisions page 10c).
# Builds the Workbench image in Azure from src/workbench and rolls the container app to it. No Docker on the machine.
# Safe to run again: every run makes a new image tag and a new revision; the previous revision stays (roll back = activate it).
# Run from the repo root or anywhere: it finds src/workbench relative to this script.
# Settings (identity, Key Vault references, environment variables) are NOT touched - those live in workbench-settings.ps1.
# v1.2 (21 Oct 2026, Workbench v5.41.4): the request traces' module (src\agents\app_telemetry.py, shared with the visitor page and the
# agent host) is copied into the image for the build and removed again after it, so the working tree keeps one copy. The traces stay
# off until app-telemetry.ps1 -Apply puts the connection string on the app.

$ErrorActionPreference = "Stop"

$app      = "ca-workbench-museum-demo-frc"
$rg       = "rg-museum-demo"
$sub      = "00000000-0000-0000-0000-000000000000"
$registry = "ca34282e1a3facr"
$image    = "ca-workbench-museum-demo-frc"
$fqdn     = "ca-workbench-museum-demo-frc.yourenv-00000000.francecentral.azurecontainerapps.io"
$src      = Join-Path (Split-Path $PSScriptRoot -Parent) "src\workbench"

Write-Host "== 0. Checks =="
$acct = az account show --query "{name:name, id:id}" -o json | ConvertFrom-Json
if ($acct.id -ne $sub) { Write-Host "Wrong subscription: $($acct.name). Run: az account set --subscription $sub" -ForegroundColor Red; exit 1 }
if (-not (Test-Path (Join-Path $src "Dockerfile"))) { Write-Host "No Dockerfile under $src - run git pull first" -ForegroundColor Red; exit 1 }
# v5.36: the next invoice number is read from the store and written under a lock inside the app - safe with ONE replica only. Pinning is one
# command (decisions page 10c); this check only reads the setting, it never changes it.
$maxReplicas = az containerapp show -n $app -g $rg --query "properties.template.scale.maxReplicas" -o tsv
if ("$maxReplicas".Trim() -ne "1") {
    Write-Host "  The Workbench must run as ONE replica from v5.36 on (invoice numbers). maxReplicas is now: '$maxReplicas'" -ForegroundColor Red
    Write-Host "  Pin it, then run this script again:  az containerapp update -n $app -g $rg --min-replicas 1 --max-replicas 1" -ForegroundColor Red
    exit 1
}
Write-Host "  one replica (maxReplicas 1) - invoice numbers stay continuous"
Write-Host "  subscription $($acct.name); source $src"

$tag = Get-Date -Format "yyyyMMdd-HHmmss"
# v5.19 (7 Oct): the open-licence photograph list travels in the image (the board's "licensable" count and the licence tiers read it)
$openList = Join-Path (Split-Path $PSScriptRoot -Parent) "data\curated\images_open_licence.json"
if (Test-Path $openList) {
    New-Item -ItemType Directory -Force (Join-Path $src "app\data") | Out-Null
    Copy-Item $openList (Join-Path $src "app\data\images_open_licence.json") -Force
    Write-Host "  open-licence list copied into the image"
} else { Write-Host "  no data\curated\images_open_licence.json - the licensable count stays 0 until it exists" -ForegroundColor Yellow }
# v5.36 (16 Oct): the rate card travels in the image too - its invoicing block holds what every licence invoice carries (VAT rate and its
# status, payment terms, the museum's identifiers and bank details - fictional placeholders). Without it the Workbench signs no paid licence.
$rateCard = Join-Path (Split-Path $PSScriptRoot -Parent) "data\fixtures\licence-rate-card.json"
if (-not (Test-Path $rateCard)) { Write-Host "No data\fixtures\licence-rate-card.json - run git pull first" -ForegroundColor Red; exit 1 }
New-Item -ItemType Directory -Force (Join-Path $src "app\data") | Out-Null
Copy-Item $rateCard (Join-Path $src "app\data\licence-rate-card.json") -Force
Write-Host "  rate card copied into the image (the invoice's terms)"
# v5.41.4: the request traces' module travels in the image too (one copy in the repository: src\agents)
$teleSrc = Join-Path (Split-Path $PSScriptRoot -Parent) "src\agents\app_telemetry.py"
if (-not (Test-Path $teleSrc)) { Write-Host "No src\agents\app_telemetry.py - run git pull first" -ForegroundColor Red; exit 1 }
$teleCopy = Join-Path $src "app\app_telemetry.py"
Copy-Item $teleSrc $teleCopy -Force
Write-Host "  trace module copied into the image (removed again after the build)"
Write-Host "== 1. Build the image in Azure: ${image}:$tag (about 1 minute) =="
az acr build --registry $registry --image "${image}:$tag" --file (Join-Path $src "Dockerfile") $src --output none
$buildCode = $LASTEXITCODE
Remove-Item $teleCopy -Force
if ($buildCode -ne 0) { Write-Host "The image build failed - paste the lines above" -ForegroundColor Red; exit 1 }
Write-Host "  built"

Write-Host "== 2. Roll the container app to the new image (new revision) =="
az containerapp update -n $app -g $rg --image "$registry.azurecr.io/${image}:$tag" --output none
Write-Host "  updated"

Write-Host "== 3. Revisions (newest first; want Succeeded / Running on the top row) =="
Start-Sleep -Seconds 20
az containerapp revision list -n $app -g $rg `
    --query "reverse(sort_by([].{revision:name, created:properties.createdTime, provisioning:properties.provisioningState, running:properties.runningState, traffic:properties.trafficWeight}, &created))" -o table

Write-Host "== 4. Health =="
$ok = $false
for ($i = 0; $i -lt 6 -and -not $ok; $i++) {
    try {
        $h = Invoke-RestMethod -Uri "https://$fqdn/health" -TimeoutSec 20
        Write-Host ("  " + ($h | ConvertTo-Json -Compress))
        $ok = $true
    } catch { Start-Sleep -Seconds 10 }
}
if (-not $ok) { Write-Host "  /health not answering yet - check the revisions table above and: az containerapp logs show -n $app -g $rg --tail 40" -ForegroundColor Yellow }
Write-Host ""
Write-Host "Open https://$fqdn/  (the header shows FR | EN; /health reports the build version)"
Write-Host "Roll back if needed: az containerapp revision list ... then az containerapp ingress traffic set -n $app -g $rg --revision-weight <previous>=100"
