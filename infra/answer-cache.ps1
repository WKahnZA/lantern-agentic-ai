# answer-cache.ps1 - v1.0
# The guide's answer cache (Echo v0.1.19): one Azure Managed Redis in France Central that only the visitor app's identity can use,
# through a private endpoint, with Microsoft Entra ID and no access keys. Echo uses it only once ECHO_CACHE_ENDPOINT is set (-Apply):
# the new code can be deployed before the cache exists and nothing changes; an unreachable or slow cache is skipped (fail open - the
# log says "cache: off" once) and the guide answers as it always has.
# amr-museum-demo-frc Azure Managed Redis (CAF abbreviation amr), Balanced_B0 - the smallest Balanced size - with high
#                           availability OFF: the cost estimate's $13.14 a month is the one-node price, and a lost node loses cached
#                           answers, never data (a miss is answered again). TLS 1.2, TLS only, port 10000. RediSearch (a module can
#                           only be added AT CREATION), clustering policy EnterpriseCluster and eviction NoEviction (both required
#                           for RediSearch and vector search). Access-key authentication disabled. Public network access disabled.
#   pe-amr-museum-demo-frc  private endpoint in snet-pe (group id redisEnterprise) + the private DNS zone privatelink.redis.azure.net
#                           linked to vnet-museum-demo-frc; the guide connects to amr-museum-demo-frc.francecentral.redis.azure.net:10000
#   idvisitor               access policy assignment on the database "default": id-visitor-museum-demo-frc -> access policy "default".
# Azure Managed Redis grants data access by access policy assignment, not by an Azure RBAC data role; the
#                           identity's object id is read at run time, never written here.
# Network - a private endpoint, not public access + Entra: this subscription's management-group policy turned public access off on
# Storage, Cosmos DB and Key Vault without ever showing itself as an assignment (environment.md 3: "every PaaS resource is
# private-endpoint-first"); the visitor app's environment cae-museum-demo-frc sits in snet-apps of the same VNet and already reads Key
# Vault over its private endpoint. A public cache with Entra would also work, but it would be the demo's first data service on the
# internet, and a policy could switch it off later. Cost: one snet-pe address, one DNS zone, about $7.30 a month for the endpoint.
# Section 1 checks the environment's subnet; the policy listing is informational (the policy that matters never listed itself).
# Run from the repository root (laptop or dev box, signed in to the subscription):
# .\infra\answer-cache.ps1 -Probe read only (the default): what exists, what is missing, what -Apply would set
#   .\infra\answer-cache.ps1 -Create     creates what is missing (the cache takes minutes); skips what exists - safe to rerun
#   .\infra\answer-cache.ps1 -Apply      puts ECHO_CACHE_ENDPOINT on the visitor app (a new revision), then reads /health
#   .\infra\answer-cache.ps1 -Off        removes ECHO_CACHE_ENDPOINT - the guide answers without the cache, the cache is kept
# Order: deploy-visitor.ps1 first (visitor v0.6.6 + Echo v0.1.19) - on the older image the setting does nothing.
# ECHO_CACHE_EMBED_DIRECT=1 is added by -Apply only when the gateway's models API has no embeddings operation (section 5): the
# guide then asks the model endpoint for the question's embedding with its own identity (Cognitive Services OpenAI User).
# Checked on Microsoft Learn, 13 Oct 2026:
#   azure/redis/tutorial-semantic-cache (RediSearch at creation; Enterprise clustering + NoEviction) - cli/azure/redisenterprise
#   (create/show/update; extension, CLI 2.75.0+; --access-keys-auth, --clustering-policy, --eviction-policy, --high-availability,
#   --minimum-tls-version, --modules, --public-network-access, --port) - cli/azure/redisenterprise/database/access-policy-assignment
#   (preview; --access-policy-name default, --object-id) - rest/api/redis/redisenterprisecache/access-policy-assignment/list
#   (2025-07-01: properties.user.objectId) - azure/redis/entra-for-authentication (user = object id, password = token for
#   https://redis.azure.com/.default; TLS only; refresh before expiry) - azure/redis/private-link (group id redisEnterprise; zone
#   privatelink.redis.azure.net; <name>.<region>.redis.azure.net:10000; publicNetworkAccess from API 2025-07-01) - CAF resource
#   abbreviations (amr) - cli/azure/network/private-endpoint/dns-zone-group - cli/azure/apim/api/operation - cli/azure/extension -
# cli/azure/policy/assignment (--disable-scope-strict-match).
# PowerShell 5.1 lessons kept: no 2>$null; every az call checks its exit code; existence by list, never by show; ${var} before a
# colon or a question mark; no JSON body is sent anywhere (az rest is used for GETs only).

param([switch]$Probe, [switch]$Create, [switch]$Apply, [switch]$Off)

$ErrorActionPreference = "Stop"

$rg         = "rg-museum-demo"
$sub        = "00000000-0000-0000-0000-000000000000"
$location   = "francecentral"
$amr        = "amr-museum-demo-frc"
$sku        = "Balanced_B0"
$db         = "default"
$port       = 10000
$vnet       = "vnet-museum-demo-frc"
$subnet     = "snet-pe"
$cae        = "cae-museum-demo-frc"
$pe         = "pe-$amr"
$zone       = "privatelink.redis.azure.net"
$app        = "ca-visitor-museum-demo-frc"
$identity   = "id-visitor-museum-demo-frc"
$assignment = "idvisitor"
$apim       = "apim2-museum-demo-frc"
$foundry    = "aif-museum-demo"
$embed      = "text-embedding-3-large"
$api        = "2025-07-01"
$arm        = "https://management.azure.com"

function Fail($msg) { Write-Host $msg -ForegroundColor Red; exit 1 }
function Warn($msg) { Write-Host $msg -ForegroundColor DarkYellow }
function Good($msg) { Write-Host $msg -ForegroundColor Green }
function FromJson($lines) {
    $t = (@($lines) -join "`n").Trim()
    if (-not $t) { return $null }
    return ($t | ConvertFrom-Json)
}
function ArmGet($path) {
    # one GET on the resource manager at 2025-07-01 (the version that carries publicNetworkAccess); $null if it cannot be read
    $out = az rest --method get --url "$arm${path}?api-version=$api" -o json
    if ($LASTEXITCODE -ne 0) { return $null }
    return (FromJson $out)
}

$mode = if ($Off) { "-Off" } elseif ($Create -and $Apply) { "-Create -Apply" } elseif ($Apply) { "-Apply" } elseif ($Create) { "-Create" } else { "-Probe (read only)" }
Write-Host "answer-cache.ps1 v1.0.1 $mode"

Write-Host "== 0. Checks =="
$acct = FromJson (az account show --query "{name:name, id:id}" -o json)
if ($LASTEXITCODE -ne 0 -or -not $acct) { Fail "  Not signed in. Run: az login" }
if ($acct.id -ne $sub) { Fail "  Wrong subscription: $($acct.name). Run: az account set --subscription $sub" }
$cliVer = (FromJson (az version -o json)).'azure-cli'
if ($LASTEXITCODE -ne 0 -or -not $cliVer) { Fail "  Could not read the Azure CLI version (az version)." }
$cliOk = ([version]$cliVer -ge [version]"2.75.0")
$ext = az extension list --query "[?name=='redisenterprise'].version" -o tsv
if ($LASTEXITCODE -ne 0) { Fail "  Could not list the CLI extensions." }
$extText = if ($ext) { "redisenterprise $ext" } else { "redisenterprise not installed (-Create adds it)" }
Write-Host "  subscription $($acct.name) - Azure CLI $cliVer - extension $extText"
if (-not $cliOk) { Warn "  The redisenterprise commands need Azure CLI 2.75.0 or later. Run: az upgrade" }
$prov = az provider show -n Microsoft.Cache --query registrationState -o tsv
if ($LASTEXITCODE -ne 0) { Fail "  Could not read the Microsoft.Cache resource provider." }
$locs = @(FromJson (az provider show -n Microsoft.Cache --query "resourceTypes[?resourceType=='redisEnterprise'].locations" -o json) | ForEach-Object { $_ })
$frc = ($locs -contains "France Central")
Write-Host "  provider Microsoft.Cache: $prov - Azure Managed Redis offered in France Central: $(if ($frc) { 'yes' } else { 'NOT LISTED' })"
if (-not $frc) { Fail "  France Central is not in Microsoft.Cache/redisEnterprise's locations - stop: the EU residency rule (ADR-007) keeps the cache in France." }

Write-Host "== 1. Network: where the visitor app runs, where the endpoint goes =="
$peSubnetId = az network vnet subnet list -g $rg --vnet-name $vnet --query "[?name=='$subnet'].id" -o tsv
if ($LASTEXITCODE -ne 0 -or -not $peSubnetId) { Fail "  ${vnet}/${subnet} not found in $rg." }
$caeSubnetId = az containerapp env list -g $rg --query "[?name=='$cae'].properties.vnetConfiguration.infrastructureSubnetId" -o tsv
if ($LASTEXITCODE -ne 0) { Fail "  Could not list the Container Apps environments in $rg." }
if (-not ($caeSubnetId -match ("/virtualNetworks/" + $vnet + "/subnets/"))) {
    Fail "  $cae is not in $vnet (subnet '$caeSubnetId'): the visitor app could not reach an endpoint in $subnet - stop and read ADR-014 (network)."
}
Write-Host "  $cae runs in $(($caeSubnetId -split '/')[-1]) of $vnet - the endpoint goes to $subnet of the same VNet (the Key Vault path)"
try {
    $pa = @(FromJson (az policy assignment list --disable-scope-strict-match true --query "[].{name:name, displayName:displayName}" -o json))
    if ($LASTEXITCODE -ne 0) { throw "az policy assignment list failed" }
    $named = @($pa | Where-Object { $_ -and (("" + $_.displayName + " " + $_.name) -match "redis|private ?link|private ?endpoint|public network") })
    Write-Host "  policy assignments naming Redis or private access: $($named.Count) of $($pa.Count) (informational - the policy that forced Storage, Cosmos DB and Key Vault private never listed itself)"
    foreach ($p in $named) { Write-Host "    $($p.displayName) [$($p.name)]" }
} catch { Warn "  (policy assignments could not be read - informational only, the cache is private either way)" }

Write-Host "== 2. The cache: $amr =="
$amrId = az resource list -g $rg --resource-type Microsoft.Cache/redisEnterprise --query "[?name=='$amr'].id" -o tsv
if ($LASTEXITCODE -ne 0) { Fail "  Could not list the Azure Managed Redis resources in $rg." }
if (-not $amrId -and $Create) {
    if (-not $cliOk) { Fail "  Azure CLI 2.75.0 or later is needed to create it. Run: az upgrade" }
    if ($prov -ne "Registered") {
        Write-Host "  registering the resource provider Microsoft.Cache (once per subscription)"
        az provider register -n Microsoft.Cache --wait --output none
        if ($LASTEXITCODE -ne 0) { Fail "  Could not register Microsoft.Cache." }
    }
    if (-not $ext) {
        az extension add --name redisenterprise --yes --output none
        if ($LASTEXITCODE -ne 0) { Fail "  Could not add the redisenterprise CLI extension." }
    }
    Write-Host "  creating $amr - $sku, one node, TLS 1.2, RediSearch, EnterpriseCluster, NoEviction, keys off, public access off (several minutes)"
    az redisenterprise create --cluster-name $amr -g $rg -l $location --sku $sku --high-availability Disabled `
        --minimum-tls-version 1.2 --client-protocol Encrypted --port $port --public-network-access Disabled `
        --access-keys-auth Disabled --clustering-policy EnterpriseCluster --eviction-policy NoEviction `
        --modules name=RediSearch --output none
    if ($LASTEXITCODE -ne 0) {
        Fail "  Create failed - read the error above (RequestDisallowedByPolicy: note the policy name; a SKU or region refusal: stop, do not change the size here)."
    }
    $amrId = az resource list -g $rg --resource-type Microsoft.Cache/redisEnterprise --query "[?name=='$amr'].id" -o tsv
    if ($LASTEXITCODE -ne 0 -or -not $amrId) { Fail "  Created, but $amr does not list yet - run -Probe in a minute." }
    Good "  created"
}
$amrHost = ""; $amrPort = $port; $cacheReady = $false
if (-not $amrId) {
    Warn "  missing - .\infra\answer-cache.ps1 -Create creates it"
} else {
    $c = ArmGet $amrId
    $d = ArmGet "$amrId/databases/$db"
    if (-not $c -or -not $d) { Fail "  Could not read $amr or its database '$db' (resource manager, $api)." }
    $amrHost = $c.properties.hostName
    if ($d.properties.port) { $amrPort = $d.properties.port }
    $mods = @($d.properties.modules | ForEach-Object { $_.name })
    Write-Host ("  {0} - high availability {1} - TLS {2}+ - public network access {3} - state {4} / {5}" -f $c.sku.name, $c.properties.highAvailability,
        $c.properties.minimumTlsVersion, $c.properties.publicNetworkAccess, $c.properties.provisioningState, $c.properties.resourceState)
    Write-Host ("  database '{0}': clustering {1} - eviction {2} - modules {3} - access keys {4} - protocol {5} - port {6}" -f $db,
        $d.properties.clusteringPolicy, $d.properties.evictionPolicy, ($mods -join ","), $d.properties.accessKeysAuthentication, $d.properties.clientProtocol, $amrPort)
    Write-Host "  host: ${amrHost}:${amrPort}"
    $wrong = @()
    if ($mods -notcontains "RediSearch") { $wrong += "RediSearch is not enabled - a module can only be added at creation: the cache must be deleted and created again" }
    if ($d.properties.clusteringPolicy -ne "EnterpriseCluster") { $wrong += "clustering policy is not EnterpriseCluster - set at creation only: delete and create again" }
    if ($d.properties.evictionPolicy -ne "NoEviction") { $wrong += "eviction policy is not NoEviction (RediSearch needs it)" }
    foreach ($w in $wrong) { Write-Host "  WRONG: $w" -ForegroundColor Red }
    if ($d.properties.accessKeysAuthentication -ne "Disabled") { Warn "  access keys are enabled - turn them off on the cache's Authentication page (Learn: Disable access key authentication)" }
    if ($c.properties.publicNetworkAccess -ne "Disabled") { Warn "  public network access is not Disabled - az redisenterprise update -n $amr -g $rg --public-network-access Disabled" }
    $cacheReady = ($wrong.Count -eq 0 -and $c.properties.provisioningState -eq "Succeeded" -and $amrHost)
}

Write-Host "== 3. Private endpoint and DNS =="
$peQuery = "[?name=='$pe'].{id:id, state:privateLinkServiceConnections[0].privateLinkServiceConnectionState.status}"
$peRow = @(FromJson (az network private-endpoint list -g $rg --query $peQuery -o json))
if ($LASTEXITCODE -ne 0) { Fail "  Could not list the private endpoints in $rg." }
if (-not $peRow.Count -and $Create -and $amrId) {
    az network private-endpoint create -n $pe -g $rg -l $location --vnet-name $vnet --subnet $subnet --private-connection-resource-id $amrId `
        --group-id redisEnterprise --connection-name "$amr-conn" --output none
    if ($LASTEXITCODE -ne 0) { Fail "  Private endpoint $pe failed." }
    Good "  private endpoint $pe created in $subnet"
    $peRow = @(FromJson (az network private-endpoint list -g $rg --query $peQuery -o json))
}
$peOk = $false
if ($peRow.Count) {
    $peState = $peRow[0].state
    Write-Host "  $pe - connection $peState"
    $peOk = ($peState -eq "Approved")
} elseif ($amrId) { Warn "  $pe missing" } else { Warn "  $pe missing (it follows the cache)" }
$zoneId = az network private-dns zone list -g $rg --query "[?name=='$zone'].id" -o tsv
if ($LASTEXITCODE -ne 0) { Fail "  Could not list the private DNS zones in $rg." }
if (-not $zoneId -and $Create -and $amrId) {
    az network private-dns zone create -g $rg -n $zone --output none
    if ($LASTEXITCODE -ne 0) { Fail "  DNS zone $zone failed." }
    $zoneId = "created"; Good "  DNS zone $zone created"
}
$linked = $false
if ($zoneId) {
    $links = @(az network private-dns link vnet list -g $rg -z $zone --query "[].virtualNetwork.id" -o tsv)
    if ($LASTEXITCODE -ne 0) { Fail "  Could not list the links of $zone." }
    $linked = (@($links | Where-Object { $_ -match ("/virtualNetworks/" + $vnet + "$") }).Count -gt 0)
    if (-not $linked -and $Create) {
        az network private-dns link vnet create -g $rg -n "link-$vnet" -z $zone -v $vnet -e false --output none
        if ($LASTEXITCODE -ne 0) { Fail "  Could not link $zone to $vnet." }
        $linked = $true; Good "  $zone linked to $vnet"
    }
    Write-Host "  zone $zone - linked to ${vnet}: $linked"
} else { Warn "  zone $zone missing" }
$zg = ""
if ($peRow.Count) {
    $zg = az network private-endpoint dns-zone-group list -g $rg --endpoint-name $pe --query "[].name" -o tsv
    if ($LASTEXITCODE -ne 0) { Fail "  Could not read the DNS zone group of $pe." }
    if (-not $zg -and $Create -and $zoneId) {
        az network private-endpoint dns-zone-group create -g $rg --endpoint-name $pe -n default --private-dns-zone $zone --zone-name redis --output none
        if ($LASTEXITCODE -ne 0) { Fail "  Could not attach $zone to $pe." }
        $zg = "default"; Good "  DNS zone group attached to $pe"
    }
    $zgText = if ($zg) { $zg } else { "none" }
    Write-Host "  DNS zone group on ${pe}: $zgText"
}
if ($zoneId) {
    $recs = az network private-dns record-set a list -g $rg -z $zone --query "[].{name:name, ip:aRecords[0].ipv4Address}" -o tsv
    if ($LASTEXITCODE -eq 0 -and $recs) { foreach ($r in @($recs)) { Write-Host "    A record: $r" } }
}
$netOk = ($peOk -and $linked -and [bool]$zg)

Write-Host "== 4. Who may use the cache: the visitor app's identity only =="
$oid = az identity list -g $rg --query "[?name=='$identity'].principalId" -o tsv
if ($LASTEXITCODE -ne 0 -or -not $oid) { Fail "  $identity not found in $rg." }
$accessOk = $false
if ($amrId) {
    $apa = ArmGet "$amrId/databases/$db/accessPolicyAssignments"
    if (-not $apa) { Fail "  Could not read the access policy assignments of $amr." }
    $mine = @(@($apa.value) | Where-Object { $_ -and $_.properties.user.objectId -eq $oid })
    if (-not $mine.Count -and $Create) {
        az redisenterprise database access-policy-assignment create --cluster-name $amr -g $rg --database-name $db `
            --access-policy-assignment-name $assignment --access-policy-name default --object-id $oid --output none
        if ($LASTEXITCODE -ne 0) { Fail "  Could not give $identity the access policy 'default'." }
        Good "  $identity -> access policy 'default' (assignment $assignment)"
        $apa = ArmGet "$amrId/databases/$db/accessPolicyAssignments"
        $mine = @(@($apa.value) | Where-Object { $_ -and $_.properties.user.objectId -eq $oid })
    }
    if ($mine.Count) {
        Write-Host "  $identity - access policy '$($mine[0].properties.accessPolicyName)' (assignment $($mine[0].name), $($mine[0].properties.provisioningState))"
        $accessOk = $true
    } else { Warn "  $identity has no access yet - -Create assigns the access policy 'default'" }
    foreach ($o in @(@($apa.value) | Where-Object { $_ -and $_.properties.user.objectId -ne $oid })) {
        Write-Host "  also: assignment $($o.name) for object $($o.properties.user.objectId) - is it meant to be there?"
    }
} else { Write-Host "  (it follows the cache)" }

Write-Host "== 5. The question's embedding: through the gateway, or direct =="
$embedRoute = $false
$apiId = az apim api list -g $rg --service-name $apim --query "[?path=='models'].name" -o tsv
if ($LASTEXITCODE -eq 0 -and $apiId) {
    $ops = @(az apim api operation list -g $rg --service-name $apim --api-id $apiId --query "[].{method:method, url:urlTemplate}" -o tsv)
    if ($LASTEXITCODE -eq 0) { $embedRoute = (@($ops | Where-Object { $_ -match "embeddings" -or $_ -match '\s/?\*$' }).Count -gt 0) }
    $routeText = if ($embedRoute) { "yes" } else { "no - the guide will call the model endpoint directly" }
    Write-Host "  gateway $apim, API '$apiId' (path models): $(@($ops).Count) operation(s) - embeddings route: $routeText"
} else { Warn "  the gateway's models API could not be read - the guide will call the model endpoint directly" }
# v1.0.1 (14 Oct 2026, A19): "[?name=='aif-museum-demo']" found nothing - JMESPath's == is case-sensitive and the resource's
# name is written in lower case. The CLI's JMESPath (jmespath 1.x) has no lower, so the same single list call projects each account's
# name and group, and PowerShell compares the names case-insensitively (-ieq); the deployment list then uses the name as Azure returns
# it, and its names are compared the same way. Still one call each; every exit code checked.
$accts = FromJson (az cognitiveservices account list --query "[].{name:name, rg:resourceGroup}" -o json)
if ($LASTEXITCODE -ne 0) { Warn "  could not list the model resources (az cognitiveservices account list)" }
$fAcct = @(@($accts) | Where-Object { $_ -and $_.name -ieq $foundry })
if ($fAcct.Count -eq 1) {
    $fName = $fAcct[0].name
    $fRg = $fAcct[0].rg
    $deps = FromJson (az cognitiveservices account deployment list -n $fName -g $fRg --query "[].{name:name, model:properties.model.name}" -o json)
    $okDeps = ($LASTEXITCODE -eq 0)
    $dep = @(@($deps) | Where-Object { $_ -and $_.name -ieq $embed })
    if ($okDeps -and $dep.Count -ge 1) { Write-Host "  deployment $($dep[0].name) on ${fName} (group $fRg): present ($($dep[0].model))" }
    elseif ($okDeps) { Warn "  deployment $embed not found on $fName - the cache would stay off (no embeddings)" }
    else { Warn "  could not list the deployments of $fName" }
} elseif ($fAcct.Count -gt 1) {
    Warn "  $($fAcct.Count) model resources are called $foundry (in some case): $(($fAcct | ForEach-Object { $_.name + ' in ' + $_.rg }) -join ', ')"
} else { Warn "  $foundry not found (names compared in any case) - check the model resource's name" }

Write-Host "== 6. The visitor app's settings =="
$settings = @()
if ($amrHost) { $settings += "ECHO_CACHE_ENDPOINT=${amrHost}:${amrPort}" }
if (-not $embedRoute) { $settings += "ECHO_CACHE_EMBED_DIRECT=1" }
$cur = az containerapp show -n $app -g $rg --query "properties.template.containers[0].env[?name=='ECHO_CACHE_ENDPOINT'].value" -o tsv
if ($LASTEXITCODE -ne 0) { Fail "  Could not read $app." }
$curText = if ($cur) { $cur } else { "(not set - the cache is off)" }
$setText = if ($amrHost) { $settings -join " ; " } else { "(nothing yet - the cache does not exist)" }
Write-Host "  now: ECHO_CACHE_ENDPOINT = $curText"
Write-Host "  -Apply sets: $setText"

if ($Off) {
    az containerapp update -n $app -g $rg --remove-env-vars ECHO_CACHE_ENDPOINT --output none
    if ($LASTEXITCODE -ne 0) { Fail "  Could not remove ECHO_CACHE_ENDPOINT from $app." }
    Good "  ECHO_CACHE_ENDPOINT removed from $app (new revision): the guide answers without the cache; stored answers expire on their own"
}
if ($Apply) {
    if (-not $cacheReady) { Fail "  Not applied: the cache is missing, not ready or wrongly configured (section 2). Run -Create, or wait and run -Probe." }
    if (-not $netOk) { Fail "  Not applied: the private endpoint, its approval, the zone link or the zone group is missing (section 3). Run -Create." }
    if (-not $accessOk) { Fail "  Not applied: $identity has no access policy assignment (section 4). Run -Create." }
    az containerapp update -n $app -g $rg --set-env-vars $settings --output none
    if ($LASTEXITCODE -ne 0) { Fail "  Could not set the visitor app's settings." }
    Good "  APPLIED to $app (new revision): $($settings -join ' ; ')"
    $fqdn = az containerapp show -n $app -g $rg --query properties.configuration.ingress.fqdn -o tsv
    if ($LASTEXITCODE -ne 0 -or -not $fqdn) { Fail "  Could not read the address of $app." }
    $h = $null
    for ($i = 0; $i -lt 8; $i++) {
        Start-Sleep -Seconds 15
        try { $h = Invoke-RestMethod -Uri "https://$fqdn/health" -TimeoutSec 20 } catch { $h = $null }
        if ($h -and $h.cache -and $h.cache.state -ne "not configured") { break }
    }
    if (-not $h) { Warn "  /health did not answer - az containerapp logs show -n $app -g $rg --tail 40 --format text" }
    elseif (-not $h.cache) { Warn "  /health has no cache field: the running guide predates Echo v0.1.19 - run .\infra\deploy-visitor.ps1 (the setting is kept)" }
    else { Write-Host "  /health: $($h.version) - $($h.agent) - cache $($h.cache | ConvertTo-Json -Compress)" }
}

Write-Host "== Next =="
if (-not $amrId -or -not $netOk -or -not $accessOk) { Write-Host "  .\infra\answer-cache.ps1 -Create    (then -Apply)" }
elseif (-not $cur -and -not $Apply) { Write-Host "  .\infra\answer-cache.ps1 -Apply" }
Write-Host "  Test after -Apply: ask the page the same question twice (for example 'What time do you close today?'), then open /health"
Write-Host "  on the app's own address: cache state on, lookups 2, hits 1, setup_s per step. A log line 'cache: off (auth: TimeoutError after"
Write-Host "  5.00 s)' names the failing step (connect, tls, auth, index, embed, lookup, store) and its time; /health shows it as last_failure."
Write-Host "  The evaluation runner must send the header X-Echo-Cache: bypass - it measures the guide, not the cache."
Write-Host "done"
