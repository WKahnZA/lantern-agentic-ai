# day2-posture.ps1 - v1.0, 7 Oct 2026 - what the demonstration environment actually has for day-2 operations, read in one go.
# Dev box or laptop (az login done), any folder:   <repo>\infra\day2-posture.ps1
# READ-ONLY. Prints, per service: where it runs, its tier, its redundancy (zones, backup, replication), and where its logs go
# the facts docs/day-2-operations.md needs (section 4, "what France Central's loss would mean today"). Nothing is changed.
param()

$ErrorActionPreference = "Continue"
$rg = "rg-museum-demo"
$sub = az account show --query id -o tsv
if ([string]::IsNullOrWhiteSpace($sub)) { Write-Host "az login first" -ForegroundColor Red; exit 1 }

function Show($title, $block) {
    Write-Host "`n== $title =="
    try { & $block } catch { Write-Host "  could not read: $($_.Exception.Message)" -ForegroundColor Yellow }
}

Show "1. Event store - Cosmos DB (backup mode, zones, regions, failover)" {
    $q = "{backup:backupPolicy, zones:locations[].isZoneRedundant, regions:locations[].locationName, "
    $q += "failover:enableAutomaticFailover, multiWrite:enableMultipleWriteLocations, capacity:capabilities[].name}"
    az cosmosdb show -n cosmos-museum-demo-frc -g $rg --query $q -o json
}

Show "2. The two indexes - AI Search (tier, replicas, partitions)" {
    foreach ($s in @("srch-museum-researcher-frc", "srch-museum-public-frc")) {
        $q = "{name:name, tier:sku.name, replicas:replicaCount, partitions:partitionCount, location:location}"
        az search service show -n $s -g $rg --query $q -o json
    }
}

Show "3. Images - Storage (replication)" {
    az storage account show -n stmuseumdemo002 -g $rg --query "{sku:sku.name, location:location, secondary:secondaryLocation}" -o json
}

Show "4. Container registry (tier, geo-replication)" {
    az acr show -n ca34282e1a3facr -g $rg --query "{sku:sku.name, location:location}" -o json
    az acr replication list -r ca34282e1a3facr --query "[].{region:location, status:provisioningState}" -o table
}

Show "5. Container Apps environment (zones, logs destination)" {
    $q = "{zoneRedundant:properties.zoneRedundant, logs:properties.appLogsConfiguration.destination, "
    $q += "workspace:properties.appLogsConfiguration.logAnalyticsConfiguration.customerId, location:location}"
    az containerapp env show -n cae-museum-demo-frc -g $rg --query $q -o json
}

Show "6. The three apps (min/max replicas, active revisions)" {
    foreach ($a in @("ca-workbench-museum-demo-frc", "ca-agents-museum-demo-frc", "ca-visitor-museum-demo-frc")) {
        $q = "{app:name, min:properties.template.scale.minReplicas, max:properties.template.scale.maxReplicas, "
        $q += "revisionMode:properties.configuration.activeRevisionsMode, latest:properties.latestRevisionName}"
        az containerapp show -n $a -g $rg --query $q -o json
    }
}

Show "7. Publishing sequence - Functions (plan, zones)" {
    az functionapp show -n func-saga-museum-demo-frc -g $rg --query "{sku:sku, location:location, state:state}" -o json
    az functionapp plan list -g $rg --query "[].{plan:name, sku:sku.name, zones:zoneRedundant}" -o table
}

Show "8. Gateway - API Management (tier, units, zones)" {
    $q = "{sku:sku.name, units:sku.capacity, zones:zones, location:location}"
    az apim show -n apim2-museum-demo-frc -g $rg --query $q -o json
}

Show "9. Models - the Foundry resource and its deployments (location, SKU)" {
    $acct = az cognitiveservices account list -g $rg --query "[?kind=='AIServices' || kind=='OpenAI'].name | [0]" -o tsv
    Write-Host "  resource: $acct"
    az cognitiveservices account show -n $acct -g $rg --query "{location:location, kind:kind, sku:sku.name}" -o json
    $q = "[].{name:name, sku:sku.name, model:properties.model.name, version:properties.model.version}"
    az cognitiveservices account deployment list -n $acct -g $rg --query $q -o table
}

Show "10. Key Vault (soft delete, purge protection)" {
    $q = "{softDelete:properties.enableSoftDelete, purge:properties.enablePurgeProtection, location:location}"
    az keyvault show -n kv-museum-demo-frc -g $rg --query $q -o json
}

Show "11. Monitoring - workspace retention, alert rules, budgets" {
    az monitor log-analytics workspace show -n log-museum-demo-frc -g $rg --query "{retentionDays:retentionInDays, location:location}" -o json
    Write-Host "  metric alerts:"
    az monitor metrics alert list -g $rg --query "[].{name:name, enabled:enabled, severity:severity}" -o table
    Write-Host "  scheduled-query (log) alerts:"
    az monitor scheduled-query list -g $rg --query "[].{name:name, enabled:enabled, severity:severity}" -o table
    Write-Host "  budgets:"
    az consumption budget list --query "[].{name:name, amount:amount, grain:timeGrain}" -o table
}

Write-Host "`nKeep everything above."
