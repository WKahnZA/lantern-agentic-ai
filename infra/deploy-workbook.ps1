# deploy-workbook.ps1 - v1.0
# Creates or updates the operator workbook "MNAR - operator view" in Azure Monitor from infra\workbook-operator.json
# (Microsoft.Insights/workbooks, kind shared, saved against the one Log Analytics workspace log-museum-demo-frc), prints its
# portal link, and - unless -NoWorkbenchLink is given - sets INSIGHTS_WORKBOOK_URL on the Workbench container app so the
# operator board's "Open the workbook" button points at it (Workbench v5.13; this creates a new Workbench revision).
# Safe to run again: the workbook keeps one fixed id, so a second run updates it in place.
# Needs: Contributor on the resource group (workbooks/write) - the same rights that created every other resource.
# Run from the repo root on either machine (laptop REPO folder or dev box).\infra\deploy-workbook.ps1
# No "2>$null" anywhere (Windows PowerShell 5.1 + strict mode turns a redirected az error line into a crash - 2 Oct lesson);
# every az call checks its exit code. The JSON is read and written as UTF-8 without BOM explicitly - Get-Content in 5.1
# would read a BOM-less file as ANSI and az rest wants no BOM.

param([switch]$NoWorkbenchLink)

$ErrorActionPreference = "Stop"

$rg        = "rg-museum-demo"
$sub       = "00000000-0000-0000-0000-000000000000"
$location  = "francecentral"
$law       = "/subscriptions/$sub/resourceGroups/$rg/providers/Microsoft.OperationalInsights/workspaces/log-museum-demo-frc"
$wbName    = "6f1c2a3e-0b4d-4c8e-9a7f-2026100400a1"     # fixed id: the same workbook is updated on every run
$wbId      = "/subscriptions/$sub/resourceGroups/$rg/providers/Microsoft.Insights/workbooks/$wbName"
$apiVer    = "2023-06-01"
$workbench = "ca-workbench-museum-demo-frc"
$root      = Split-Path $PSScriptRoot -Parent
$source    = Join-Path $root "infra\workbook-operator.json"

function Fail($msg) { Write-Host $msg -ForegroundColor Red; exit 1 }

Write-Host "== 0. Checks =="
$acct = az account show --query "{name:name, id:id}" -o json | ConvertFrom-Json
if ($acct.id -ne $sub) { Fail "Wrong subscription: $($acct.name). Run: az account set --subscription $sub" }
if (-not (Test-Path $source)) { Fail "Missing infra\workbook-operator.json - run git pull / sync first" }
$utf8 = New-Object System.Text.UTF8Encoding $false
$content = [System.IO.File]::ReadAllText($source, [System.Text.Encoding]::UTF8)
try { $null = $content | ConvertFrom-Json } catch { Fail "infra\workbook-operator.json is not valid JSON: $($_.Exception.Message)" }
Write-Host "  subscription $($acct.name); workbook source $([math]::Round($content.Length / 1KB)) KB"

Write-Host "== 1. Create or update the workbook =="
$body = @{
    location   = $location
    kind       = "shared"
    properties = @{
        displayName    = "MNAR - operator view"
        category       = "workbook"
        description    = "Gateway calls and tokens, agent host runs, Workbench requests, publishing sequence, errors - Lantern"
        serializedData = $content
        sourceId       = $law
        version        = "Notebook/1.0"
    }
} | ConvertTo-Json -Depth 6 -Compress
$bodyFile = Join-Path $env:TEMP "workbook-body.json"
[System.IO.File]::WriteAllText($bodyFile, $body, $utf8)
$result = az rest --method put --url "${wbId}?api-version=$apiVer" --body "@$bodyFile" --query "{name:name, display:properties.displayName, modified:properties.timeModified}" -o json
if ($LASTEXITCODE -ne 0) { Fail "  The workbook write failed - read the error above. Nothing else was changed." }
Remove-Item $bodyFile -ErrorAction SilentlyContinue
Write-Host "  saved: $result"

$url = "https://portal.azure.com/#resource$wbId/workbook"
Write-Host "== 2. Portal link =="
Write-Host "  $url"

if ($NoWorkbenchLink) {
    Write-Host "== 3. Workbench link skipped (-NoWorkbenchLink) =="
} else {
    Write-Host "== 3. Point the Workbench's operator board at it (new revision, ~1 minute) =="
    az containerapp update -n $workbench -g $rg --set-env-vars "INSIGHTS_WORKBOOK_URL=$url" --output none
    if ($LASTEXITCODE -ne 0) { Fail "  Could not set INSIGHTS_WORKBOOK_URL on $workbench - the workbook itself is saved; set the variable by hand." }
    Write-Host "  set INSIGHTS_WORKBOOK_URL on $workbench"
}
Write-Host "done - open the link above (sign in as yourself); the first panels fill as soon as the components have written logs in the chosen time range."
