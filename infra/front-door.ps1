# front-door.ps1 - v1.1.2 (13 Oct 2026, night: cost comments in dollars, as Microsoft's price list) - puts the public visitor guide behind Azure Front Door (Standard): edge TLS, rate limiting,
# the origin reachable ONLY through the edge. Run on the laptop or the dev box, signed in (az login). Idempotent: every step checks
# first, so a second run after a stop carries on where the first one ended. v1 was never run.
# .\infra\front-door.ps1 # create (about 10-15 min incl. propagation; nothing to answer while it runs)
# .\infra\front-door.ps1 -Status # read-only: what exists, the public address, the origin lock, the rate limit
#   .\infra\front-door.ps1 -Remove         # tear down (keeps the container app)
# .\infra\front-door.ps1 -RateLimit 120 # another limit per client address on /ask (default 300 a minute)
# v1.1.1 (13 Oct 2026, evening) - the closing hint named make_qr.py --base; the script takes --page or reads VISITOR_PAGE (found before it was run).
# v1.1 - every command checked against Microsoft Learn on 13 Oct 2026 (az afd reference: the cdn extension for CLI 2.85+;
# Security Policies REST API 2025-04-15; Front Door WAF Policies REST API 2026-04-01; Front Door health probes article):
#   - Windows PowerShell 5.1: an az error on stderr under ErrorActionPreference Stop ends a script - the "does it exist?" checks
# now read quietly (v1's first check would have stopped the run); every create stops with a clear line if it fails
#   - no extension prompt: az afd moved to the cdn extension (CLI 2.85+) - it installs without asking and the command runs
# the WAF policy and its rate-limit rule, and the security policy, are written through the ARM REST API (az rest): the
#     current CLI dropped the parameters v1 used (waf-policy rule --defer; security-policy --domains/--waf-policy)
#   - the route accepts HTTP as well as HTTPS so the HTTPS redirect can act (the documented default; v1 accepted HTTPS only)
#   - no health probe: one origin. Microsoft Learn (Health probes): "If your origin group has a single origin, you can disable
# health probes to reduce the load on your application" - v1 probed /health with GET from every edge, and /health runs a search
#   - the rate limit is 300 requests a minute per client address (was 60): visitors on a museum's guest Wi-Fi share one address;
# the page's own per-session limit and the gateway's token cap stay in front of the cost
#   - the lock check asks for the page (/): /health stays open by design for the platform's probe, so v1's check could never pass
# What it does (cost about USD 35 a month at list price - Standard profile + one endpoint; traffic in cents):
#   1. a Front Door Standard profile and endpoint (fde-museum-demo)  -> the public address  https://<endpoint>.z01.azurefd.net
#   2. an origin group without a health probe, one origin = the visitor container app's FQDN
#   3. a route: everything, HTTP redirected to HTTPS, HTTPS to the origin, caching OFF (no cache configuration on the route:
#      answers are personal; static files and pictures carry their own browser cache header)
#   4. a WAF policy (Standard tier = custom rules only): rate limit per client address on /ask, linked to the endpoint. (The
#      managed rule sets need Premium, about USD 296 a month more at list - not bought for a demonstration; named on the register slide.)
# 5. it waits until Front Door answers (propagation), so the guide is never unreachable in between; then
#   6. the ORIGIN LOCK: the container app accepts requests only when they carry Front Door's header X-Azure-FDID = this profile's
#      id (the app's env var FRONTDOOR_ID; the app returns 403 otherwise, /health excepted - src/visitor/app/main.py). Container
# Apps consumption ingress has no service-tag restriction, so the header check is the lock. deploy-visitor.ps1 keeps the
#      variable (it updates the image and removes only VISITOR_STUB).
# After: the QR codes (data/make_qr.py, which reads VISITOR_PAGE or takes --page), the runners ($env:VISITOR_PAGE) and the deck's address use the Front Door host -
# the container's own address answers 403 once the lock holds.
param([switch]$Status, [switch]$Remove, [int]$RateLimit = 300, [string]$Profile = "afd-museum-demo-frc", [string]$Endpoint = "fde-museum-demo",
      [string]$App = "ca-visitor-museum-demo-frc", [string]$Rg = "rg-museum-demo")
$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$env:AZURE_EXTENSION_USE_DYNAMIC_INSTALL = "yes_without_prompt"      # az afd: the cdn extension installs without a question
$env:AZURE_EXTENSION_RUN_AFTER_DYNAMIC_INSTALL = "true"              # ... and the command that needed it still runs
$sub = "00000000-0000-0000-0000-000000000000"
$cdnApi = "2025-04-15"     # Microsoft.Cdn (security policies) - Microsoft Learn, 13 Oct 2026
$wafApi = "2026-04-01"     # Microsoft.Network FrontDoorWebApplicationFirewallPolicies - Microsoft Learn, 13 Oct 2026
$waf = "wafmuseumdemo"     # letters and digits only
$wafId = "/subscriptions/$sub/resourceGroups/$Rg/providers/Microsoft.Network/FrontDoorWebApplicationFirewallPolicies/$waf"
$spId = "/subscriptions/$sub/resourceGroups/$Rg/providers/Microsoft.Cdn/profiles/$Profile/securityPolicies/sp-visitor"

function Exists([string[]]$cmd) {
    # quiet on purpose: under Windows PowerShell 5.1 an az error on stderr would otherwise end the script
    $old = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    $null = az @cmd --only-show-errors 2>&1
    $ok = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = $old
    return $ok
}
function Must([string]$what) {
    if ($LASTEXITCODE -ne 0) { Write-Host "STOPPED at: $what - nothing after it ran. Keep this window; a second run carries on." -ForegroundColor Red; exit 1 }
}
function Put-Arm([string]$id, [string]$api, [string]$json, [string]$what) {
    $tmp = Join-Path $env:TEMP ("afd-" + [guid]::NewGuid().ToString() + ".json")
    [System.IO.File]::WriteAllText($tmp, $json)
    $url = "${id}?api-version=$api"
    az rest --method put --url $url --body "@$tmp" --output none
    $code = $LASTEXITCODE
    Remove-Item $tmp -ErrorAction SilentlyContinue
    if ($code -ne 0) { Write-Host "STOPPED at: $what - nothing after it ran. Keep this window; a second run carries on." -ForegroundColor Red; exit 1 }
}

$acct = az account show --query id -o tsv
if ($acct -ne $sub) { Write-Host "Wrong subscription. Run: az account set --subscription $sub" -ForegroundColor Red; exit 1 }
$fqdn = az containerapp show -n $App -g $Rg --query properties.configuration.ingress.fqdn -o tsv
if (-not $fqdn) { Write-Host "The visitor app $App was not found in $Rg - nothing done." -ForegroundColor Red; exit 1 }

if ($Remove) {
    Write-Host "== removing Front Door $Profile (the container app stays) =="
    az containerapp update -n $App -g $Rg --remove-env-vars FRONTDOOR_ID --output none
    if (Exists @("afd","profile","show","-g",$Rg,"--profile-name",$Profile)) { az afd profile delete -g $Rg --profile-name $Profile --yes --only-show-errors }
    $old = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    $null = az rest --method delete --url "${wafId}?api-version=$wafApi" 2>&1
    $ErrorActionPreference = $old
    Write-Host "removed; the app answers on its own address again"; exit 0
}

if ($Status) {
    Write-Host "== Front Door status =="
    if (-not (Exists @("afd","profile","show","-g",$Rg,"--profile-name",$Profile))) { Write-Host "no profile $Profile - the app answers on https://$fqdn only"; exit 0 }
    $host_ = az afd endpoint show -g $Rg --profile-name $Profile --endpoint-name $Endpoint --query hostName -o tsv
    $fdid = az afd profile show -g $Rg --profile-name $Profile --query frontDoorId -o tsv
    $env_ = az containerapp show -n $App -g $Rg --query "properties.template.containers[0].env[?name=='FRONTDOOR_ID'].value | [0]" -o tsv
    $probe = az afd origin-group show -g $Rg --profile-name $Profile --origin-group-name "og-visitor" --query "healthProbeSettings" -o tsv
    $limit = az rest --method get --url "${wafId}?api-version=$wafApi" --query "properties.customRules.rules[0].rateLimitThreshold" -o tsv
    Write-Host ("  public address  https://{0}" -f $host_)
    Write-Host ("  origin          https://{0}  (locked to FDID: {1})" -f $fqdn, $(if ($env_ -and $env_ -eq $fdid) { "yes" } else { "NO - run without -Status" }))
    Write-Host ("  health probe    {0}" -f $(if ($probe) { "on" } else { "off (one origin)" }))
    Write-Host ("  rate limit      {0} requests a minute per address on /ask" -f $limit)
    az afd route show -g $Rg --profile-name $Profile --endpoint-name $Endpoint --route-name "visitor" --query "{https:httpsRedirect, protocols:supportedProtocols, caching:cacheConfiguration}" -o json
    exit 0
}

Write-Host "== 1. profile + endpoint ($Profile / $Endpoint, Standard) =="
if (-not (Exists @("afd","profile","show","-g",$Rg,"--profile-name",$Profile))) {
    az afd profile create -g $Rg --profile-name $Profile --sku Standard_AzureFrontDoor --output none
    Must "the Front Door profile"
}
if (-not (Exists @("afd","endpoint","show","-g",$Rg,"--profile-name",$Profile,"--endpoint-name",$Endpoint))) {
    az afd endpoint create -g $Rg --profile-name $Profile --endpoint-name $Endpoint --enabled-state Enabled --output none
    Must "the endpoint"
}
$host_ = az afd endpoint show -g $Rg --profile-name $Profile --endpoint-name $Endpoint --query hostName -o tsv
$epId = az afd endpoint show -g $Rg --profile-name $Profile --endpoint-name $Endpoint --query id -o tsv
Write-Host "  public address: https://$host_"

Write-Host "== 2. origin group (no health probe - one origin) + origin (the visitor app) =="
if (-not (Exists @("afd","origin-group","show","-g",$Rg,"--profile-name",$Profile,"--origin-group-name","og-visitor"))) {
    az afd origin-group create -g $Rg --profile-name $Profile --origin-group-name "og-visitor" `
        --sample-size 4 --successful-samples-required 3 --additional-latency-in-milliseconds 50 --output none
    Must "the origin group"
}
if (-not (Exists @("afd","origin","show","-g",$Rg,"--profile-name",$Profile,"--origin-group-name","og-visitor","--origin-name","visitor-app"))) {
    az afd origin create -g $Rg --profile-name $Profile --origin-group-name "og-visitor" --origin-name "visitor-app" `
        --host-name $fqdn --origin-host-header $fqdn --priority 1 --weight 1000 --enabled-state Enabled --http-port 80 --https-port 443 --output none
    Must "the origin"
}

Write-Host "== 3. route: everything, HTTP redirected to HTTPS, no caching =="
if (-not (Exists @("afd","route","show","-g",$Rg,"--profile-name",$Profile,"--endpoint-name",$Endpoint,"--route-name","visitor"))) {
    az afd route create -g $Rg --profile-name $Profile --endpoint-name $Endpoint --route-name "visitor" `
        --origin-group "og-visitor" --supported-protocols Http Https --https-redirect Enabled --forwarding-protocol HttpsOnly `
        --patterns-to-match "/*" --link-to-default-domain Enabled --output none
    Must "the route"
}

Write-Host "== 4. WAF (Standard: custom rules) - $RateLimit requests a minute per address on /ask =="
$wafJson = @"
{
  "location": "Global",
  "sku": { "name": "Standard_AzureFrontDoor" },
  "properties": {
    "policySettings": { "enabledState": "Enabled", "mode": "Prevention" },
    "customRules": { "rules": [ {
      "name": "ratelimitask", "priority": 10, "enabledState": "Enabled", "ruleType": "RateLimitRule",
      "rateLimitDurationInMinutes": 1, "rateLimitThreshold": $RateLimit,
      "groupBy": [ { "variableName": "SocketAddr" } ],
      "matchConditions": [ { "matchVariable": "RequestUri", "operator": "Contains", "negateCondition": false,
                             "matchValue": [ "/ask" ], "transforms": [ "Lowercase" ] } ],
      "action": "Block" } ] }
  }
}
"@
Put-Arm $wafId $wafApi $wafJson "the WAF policy"
for ($i = 0; $i -lt 12; $i++) {
    $ps = az rest --method get --url "${wafId}?api-version=$wafApi" --query "properties.provisioningState" -o tsv
    if ($ps -eq "Succeeded") { break }
    Start-Sleep -Seconds 10
}
Write-Host "  WAF policy: $ps"
$spJson = @"
{ "properties": { "parameters": {
  "type": "WebApplicationFirewall",
  "wafPolicy": { "id": "$wafId" },
  "associations": [ { "domains": [ { "id": "$epId" } ], "patternsToMatch": [ "/*" ] } ] } } }
"@
Put-Arm $spId $cdnApi $spJson "the security policy (WAF on the endpoint)"
Write-Host "  linked to the endpoint"

Write-Host "== 5. wait for Front Door to answer (propagation, usually 5-10 minutes) =="
$ok = $false
for ($i = 0; $i -lt 24 -and -not $ok; $i++) {
    try { $h = Invoke-RestMethod -Uri "https://$host_/health" -TimeoutSec 20; Write-Host ("  via Front Door: " + ($h | ConvertTo-Json -Compress)); $ok = $true } catch { Start-Sleep -Seconds 30 }
}
if (-not $ok) {
    Write-Host "  Front Door is not answering yet - the lock was NOT set, so the guide stays reachable on its own address." -ForegroundColor Yellow
    Write-Host "  Run this script again in 10 minutes: it skips what exists and sets the lock." -ForegroundColor Yellow
    exit 0
}

Write-Host "== 6. the origin lock: the app accepts Front Door's requests only =="
$fdid = az afd profile show -g $Rg --profile-name $Profile --query frontDoorId -o tsv
if (-not $fdid) { Write-Host "STOPPED: the profile's Front Door id was empty - the lock was NOT set. Keep this window." -ForegroundColor Red; exit 1 }
az containerapp update -n $App -g $Rg --set-env-vars "FRONTDOOR_ID=$fdid" --output none
Must "the origin lock (FRONTDOOR_ID on the app)"
Write-Host "  FRONTDOOR_ID set on the app - a new revision rolls (about a minute)"
$code = 0
for ($i = 0; $i -lt 8 -and $code -ne 403; $i++) {
    Start-Sleep -Seconds 20
    try { $r = Invoke-WebRequest -Uri "https://$fqdn/" -UseBasicParsing -TimeoutSec 20; $code = [int]$r.StatusCode }
    catch { try { $code = [int]$_.Exception.Response.StatusCode } catch { $code = -1 } }
}
if ($code -eq 403) { Write-Host "  direct origin refuses the page (403): the lock holds" }
else { Write-Host "  direct origin answered $code, not 403 - check with .\infra\front-door.ps1 -Status in a minute" -ForegroundColor Yellow }
try { $h = Invoke-RestMethod -Uri "https://$host_/health" -TimeoutSec 20; Write-Host ("  via Front Door after the lock: " + ($h | ConvertTo-Json -Compress)) }
catch { Write-Host "  Front Door did not answer right after the lock - check with -Status in a minute" -ForegroundColor Yellow }
Write-Host ""
Write-Host "Public address: https://$host_"
Write-Host "Next: the runners use it - `$env:VISITOR_PAGE = `"https://$host_`" ; the QR codes: python data\make_qr.py (it reads VISITOR_PAGE; or --page https://$host_) ; the deck."
