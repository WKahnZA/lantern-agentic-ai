# whatif-prod.ps1 - unit 23 (16 Oct 2026); unit 34 (19 Oct 2026): any region. A WHAT-IF of the production templates against a
# subscription: it shows what WOULD be created and changes nothing. There is no deploy switch in this script, on purpose: the
# production target state is never deployed to the demo subscription (Alex, 16 Oct 18:56).
# It (1) works out the region from prod.bicepparam (else main.bicep's default) and its codes and partner from regions.json - and
# stops with a plain message if a code is missing, (2) checks the sign-in, (3) reads the three model versions from a running
# Foundry resource (read-only), (4) runs a READ-ONLY region pre-flight: one line per item, OK or MISSING with what to change,
# (5) sets the values only the museum can give for this run - defaults are labelled what-if values, (6) checks roles.resolved.json
# is real (not the CI stub), (7) builds the template, (8) runs az deployment sub what-if.
# Dev box or laptop (az login done; Bicep CLI from az bicep install), in infra\bicep, after resolve-roles.ps1:
#   powershell -ExecutionPolicy Bypass -File whatif-prod.ps1                 (pre-flight, build, what-if)
#   powershell -ExecutionPolicy Bypass -File whatif-prod.ps1 -PreflightOnly  (the region checks only)
# OK:          "PRE-FLIGHT: all OK", then the what-if lists resources to Create (green +) and ends with "WHAT-IF DONE - nothing
# was deployed."
# Goes wrong: a MISSING line says what to change; an "InvalidTemplate" or "BCP" line names the file and line; paste only that line.
param(
    [string]$ModelsFrom = "aif-museum-demo",     # a running Foundry resource to read the model versions from
    [string]$ModelsRg = "rg-museum-demo",
    [string]$Owner = "what-if (museum to set)",
    [string]$CostCentre = "what-if (museum to set)",
    [string]$OpsEmail = "",
    [string]$WorkbenchClientId = "00000000-0000-0000-0000-000000000011",   # the demo's "MNAR Workbench" registration - what-if only
    [int]$Budget = 0,
    [switch]$WithApps,
    [switch]$PreflightOnly
)
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $here

# ---- (1) the region: prod.bicepparam, else main.bicep's default; codes and partner from regions.json (unit 34)
function Read-Setting([string]$Text, [string]$Pattern) {
    $hit = [regex]::Match($Text, $Pattern)
    if ($hit.Success) { return $hit.Groups[1].Value }
    return ""
}
$paramText = Get-Content prod.bicepparam -Raw
$mainText = Get-Content main.bicep -Raw
$regionTable = Get-Content regions.json -Raw | ConvertFrom-Json
$region = Read-Setting $paramText "(?m)^param\s+location\s*=\s*'([^']+)'"
if (-not $region) { $region = Read-Setting $mainText "(?m)^param\s+location\s+string\s*=\s*'([^']+)'" }
$row = $regionTable.regions.$region
$code = Read-Setting $paramText "(?m)^param\s+regionCode\s*=\s*'([^']+)'"
if (-not $code -and $row) { $code = $row.code }
if (-not $code) {
    Write-Host ("Region '{0}' is not in regions.json, so it has no short code for the names. Add to prod.bicepparam:" -f $region) -ForegroundColor Red
    Write-Host "  param regionCode = '<2 to 5 lower-case letters or digits>'   then run again." -ForegroundColor Red
    exit 1
}
$partner = Read-Setting $paramText "(?m)^param\s+drLocation\s*=\s*'([^']+)'"
if (-not $partner -and $row) { $partner = $row.partner }
if (-not $partner) {
    Write-Host ("Region '{0}' is not in regions.json, so it has no recommended recovery region. Add to prod.bicepparam:" -f $region) -ForegroundColor Red
    Write-Host "  param drLocation = '<a region inside the same residency area>'   then run again." -ForegroundColor Red
    exit 1
}
$partnerRow = $regionTable.regions.$partner
$partnerCode = Read-Setting $paramText "(?m)^param\s+drRegionCode\s*=\s*'([^']+)'"
if (-not $partnerCode -and $partnerRow) { $partnerCode = $partnerRow.code }
if (-not $partnerCode) {
    Write-Host ("Recovery region '{0}' is not in regions.json, so it has no short code. Add to prod.bicepparam:" -f $partner) -ForegroundColor Red
    Write-Host "  param drRegionCode = '<2 to 5 lower-case letters or digits>'   then run again." -ForegroundColor Red
    exit 1
}
if (-not $row -and -not ($paramText -match "(?m)^param\s+availabilityTestLocations\s*=")) {
    Write-Host ("Region '{0}' is not in regions.json, so it has no availability-test probes. Add to prod.bicepparam:" -f $region) -ForegroundColor Red
    Write-Host "  param availabilityTestLocations = ['<probe id>', '<probe id>', ...]   (two or more; Learn: Application Insights availability tests)   then run again." -ForegroundColor Red
    exit 1
}
$readCopy = $paramText -match "(?m)^\s*param\s+cosmosReadCopy\s*=\s*true\b"
$readRegionSet = Read-Setting $paramText "(?m)^param\s+cosmosReadRegion\s*=\s*'([^']+)'"
if ($readRegionSet) { $readAt = $readRegionSet } else { $readAt = $partner }
$depType = Read-Setting $paramText "(?m)^param\s+modelDeploymentType\s*=\s*'([^']+)'"
if (-not $depType) { $depType = Read-Setting $mainText "(?m)^param\s+modelDeploymentType\s+string\s*=\s*'([^']+)'" }
$copyText = "off"
if ($readCopy) { $copyText = "on, in $readAt" }
Write-Host ("Region {0} ({1}); recovery region {2} ({3}); Cosmos DB read copy {4}; models {5}" -f $region, $code, $partner, $partnerCode, $copyText, $depType)
$acct = az account show --query "{s:id,u:user.name}" -o json | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { Write-Host "Not signed in: az login" -ForegroundColor Red; exit 1 }
Write-Host ("Subscription {0} as {1}" -f $acct.s, $acct.u)

python compile_stub.py --check
if ($LASTEXITCODE -ne 0) { Write-Host "Run resolve-roles.ps1 first (read-only)." -ForegroundColor Red; exit 1 }

$deps = az cognitiveservices account deployment list -g $ModelsRg -n $ModelsFrom --query "[].{n:name,v:properties.model.version}" -o json | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { Write-Host "Could not read the model deployments of $ModelsFrom" -ForegroundColor Red; exit 1 }
$ver = @{}; foreach ($d in $deps) { $ver[$d.n] = $d.v }
foreach ($n in @("gpt-5.4", "gpt-5.4-mini", "text-embedding-3-large")) {
    if (-not $ver[$n]) { Write-Host "No deployment named $n on $ModelsFrom" -ForegroundColor Red; exit 1 }
    Write-Host ("  model {0,-24} version {1}" -f $n, $ver[$n])
}

# ---- (4) region pre-flight: READ-ONLY (list and show only). One line per item: OK, or MISSING with what to change.
$env:AZURE_EXTENSION_USE_DYNAMIC_INSTALL = "no"     # never prompt to install a CLI extension in the middle of a run
$missing = 0
function Write-Check([string]$Item, [bool]$Passed, [string]$Fix) {
    if ($Passed) { Write-Host ("  OK       {0}" -f $Item) -ForegroundColor Green } else { Write-Host ("  MISSING  {0} - {1}" -f $Item, $Fix) -ForegroundColor Red; $script:missing++ }
}
function Get-Squeezed([string]$Text) { return ($Text -replace "\s", "").ToLower() }
function Test-Listed($List, [string]$Where) {
    foreach ($entry in @($List)) { if ((Get-Squeezed ([string]$entry)) -eq (Get-Squeezed $Where)) { return $true } }
    return $false
}
function Test-Provider([string]$Namespace, [string]$ResourceType, [string]$Where) {
    $offered = az provider show -n $Namespace --query "resourceTypes[?resourceType=='$ResourceType'].locations[]" -o json --only-show-errors | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0) { return $false }
    return (Test-Listed $offered $Where)
}
Write-Host "Region pre-flight (read-only):"
$flexAt = az functionapp list-flexconsumption-locations --query "[].name" -o json --only-show-errors | ConvertFrom-Json
Write-Check "Flex Consumption (the publishing sequence's Functions plan) in $region" (($LASTEXITCODE -eq 0) -and (Test-Listed $flexAt $region)) "not listed there (an unknown command means: az upgrade): choose another region, or move functions.bicep to an Elastic Premium plan"
$apimSkus = az rest --method get --url ("https://management.azure.com/subscriptions/{0}/providers/Microsoft.ApiManagement/skus?api-version=2024-05-01" -f $acct.s) --query "value[?name=='StandardV2'].locations[]" -o json --only-show-errors | ConvertFrom-Json
if ($LASTEXITCODE -eq 0 -and $apimSkus) {
    Write-Check "API Management v2 (StandardV2) in $region" (Test-Listed $apimSkus $region) "the v2 tier is not offered there: choose another region"
} else {
    Write-Check "API Management v2 (service; the tier list was not readable) in $region" (Test-Provider "Microsoft.ApiManagement" "service" $region) "API Management is not offered there: choose another region"
}
$profiles = az containerapp env workload-profile list-supported -l $region --query "[].name" -o json --only-show-errors | ConvertFrom-Json
# every workload-profiles environment carries the Consumption profile the apps use; the list says the region offers them
Write-Check "Container Apps workload profiles (Consumption) in $region" (($LASTEXITCODE -eq 0) -and ($null -ne $profiles) -and (@($profiles).Count -gt 0)) "not listed there (an unknown command means: az upgrade): choose another region"
$searchTier = Read-Setting $paramText "(?ms)^param\s+search\s*=.*?sku:\s*'([^']+)'"
Write-Check "AI Search ($searchTier tier) in $region" (Test-Provider "Microsoft.Search" "searchServices" $region) "AI Search is not offered there: choose another region"
# names, versions and deployment types only: the full catalogue can pass Windows PowerShell 5.1's 2 MB JSON limit
$modelQuery = "[].{n:model.name,v:model.version,s:model.skus[].name}"
$catalogue = az cognitiveservices model list -l $region --query $modelQuery -o json --only-show-errors | ConvertFrom-Json
foreach ($n in @("gpt-5.4", "gpt-5.4-mini", "text-embedding-3-large")) {
    $offer = @($catalogue | Where-Object { $_.n -eq $n -and $_.v -eq $ver[$n] -and (@($_.s) -contains $depType) })
    Write-Check ("model {0} {1} as {2} in {3}" -f $n, $ver[$n], $depType, $region) ($offer.Count -gt 0) "not offered: set modelDeploymentType (GlobalStandard or Standard - check the residency rule, ADR-007), another version, or another region"
}
$azRegions = az account list-locations --query "[].{n:name,z:availabilityZoneMappings}" -o json --only-show-errors | ConvertFrom-Json
foreach ($zoneAt in @($region, $partner)) {
    $azRow = @($azRegions | Where-Object { $_.n -eq $zoneAt })
    $azHas = ($azRow.Count -gt 0) -and ($null -ne $azRow[0].z) -and (@($azRow[0].z).Count -gt 0)
    $tableRow = $regionTable.regions.$zoneAt
    $tableHas = $false
    if ($tableRow) { $tableHas = [bool]$tableRow.zones }
    $zoneFix = ("regions.json says zones {0} for {1}, Azure says {2}: correct regions.json (zone redundancy follows it)" -f $tableHas, $zoneAt, $azHas)
    Write-Check ("availability zones in {0} ({1})" -f $zoneAt, $(if ($azHas) { "zone-redundant" } else { "none: zone redundancy off" })) ($azHas -eq $tableHas) $zoneFix
}
$sameArea = $row -and $partnerRow -and ($row.area -eq $partnerRow.area)
Write-Check ("recovery region {0} inside the residency area of {1}" -f $partner, $region) ([bool]$sameArea) "choose drLocation from regions.json in the same area (ADR-007), or add the region there with its area and sources"
if ($readCopy) {
    Write-Check "Cosmos DB read copy in $readAt" (Test-Provider "Microsoft.DocumentDB" "databaseAccounts" $readAt) "Cosmos DB is not offered there: set cosmosReadRegion to another region of the same area"
}
$imagesSku = "Standard_LRS"
if ($row) {
    $paired = [bool]$row.pair
    if ($row.zones -and $paired) { $imagesSku = "Standard_GZRS" } elseif ($row.zones) { $imagesSku = "Standard_ZRS" } elseif ($paired) { $imagesSku = "Standard_GRS" }
}
$skuAt = az storage sku list --query "[?name=='$imagesSku' && resourceType=='storageAccounts'].locations[]" -o json --only-show-errors | ConvertFrom-Json
Write-Check "storage for the images ($imagesSku) in $region" (($LASTEXITCODE -eq 0) -and (Test-Listed $skuAt $region)) "not offered: correct zones or pair for $region in regions.json"
if ($missing -eq 0) { Write-Host "PRE-FLIGHT: all OK" -ForegroundColor Green } else { Write-Host ("PRE-FLIGHT: {0} MISSING - change what each line says (the what-if below still runs; it deploys nothing)." -f $missing) -ForegroundColor Red }
if ($PreflightOnly) { exit $(if ($missing -eq 0) { 0 } else { 1 }) }

$env:MODEL_VERSION_GPT54 = $ver["gpt-5.4"]
$env:MODEL_VERSION_GPT54MINI = $ver["gpt-5.4-mini"]
$env:MODEL_VERSION_EMBED3L = $ver["text-embedding-3-large"]
if (-not $OpsEmail) { $OpsEmail = $acct.u }
if ($Budget -le 0) { $Budget = 4000 }   # what-if value; docs/cost-model.md gives the production estimate
$env:MUSEUM_OWNER = $Owner
$env:MUSEUM_COSTCENTRE = $CostCentre
$env:MUSEUM_OPS_EMAIL = $OpsEmail
$env:MUSEUM_WORKBENCH_CLIENT_ID = $WorkbenchClientId
$env:MUSEUM_MONTHLY_BUDGET = "$Budget"
$env:MUSEUM_BUDGET_START = (Get-Date -Day 1).ToString("yyyy-MM-01")
$env:MUSEUM_DEPLOY_APPS = "false"
$env:MUSEUM_HUB_VNET_ID = ""   # unit 55: no hub in the what-if (the Workbench's private zone is linked to the solution VNet only)
# unit 57: the AI Gateway's project URLs and keys come from the Foundry portal after the deployment - empty in the what-if (before the portal step)
$env:MUSEUM_AIGW_VISITOR_URL = ""
$env:MUSEUM_AIGW_STAFF_URL = ""
$env:MUSEUM_AIGW_VISITOR_KEY = ""
$env:MUSEUM_AIGW_STAFF_KEY = ""
if ($WithApps) {
    $env:MUSEUM_DEPLOY_APPS = "true"
    $env:IMAGE_TAG_WORKBENCH = "whatif"; $env:IMAGE_TAG_AGENTS = "whatif"; $env:IMAGE_TAG_VISITOR = "whatif"
}

az bicep build --file main.bicep --stdout | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Host "BUILD FAILED - see the lines above." -ForegroundColor Red; exit 1 }
Write-Host "BUILD OK" -ForegroundColor Green

az deployment sub what-if --location $region --name ("whatif-museum-prod-" + (Get-Date -Format "yyyyMMddHHmm")) --template-file main.bicep --parameters prod.bicepparam
if ($LASTEXITCODE -ne 0) { Write-Host "WHAT-IF FAILED - see the lines above." -ForegroundColor Red; exit 1 }
Write-Host "WHAT-IF DONE - nothing was deployed." -ForegroundColor Green
if ($missing -gt 0) { Write-Host ("Pre-flight: {0} MISSING - see the lines above." -f $missing) -ForegroundColor Red }
