# front-door-edge-cache.ps1 - v1.0 (15 Oct 2026, night) - BUILT, NOT RUN (backlog A10; Alex's decision 15 is still open - nothing
# but -Probe until he says yes). Edge caching for the visitor guide's pictures and page files on the existing Front Door Standard
# profile afd-museum-demo-frc (endpoint fde-museum-demo, resource group rg-museum-demo - all made by infra/front-door.ps1 v1.1.2): ONE more
# route, "edge-cache", for /static/* and /images/* only. The pages, /ask and everything else stay on the existing uncached route
# "visitor" (front-door.ps1 step 3). The WAF (wafmuseumdemo, security policy sp-visitor) is not touched and covers the new route too.
# Run on the laptop or the dev box, signed in (az login). Windows PowerShell 5.1 or later.
#   .\infra\front-door-edge-cache.ps1 -Probe              # read-only (also the default): what exists, anything unknown, what -Apply WOULD do
# .\infra\front-door-edge-cache.ps1 -Apply # create the caching route, wait for it, check it through Front Door
#   .\infra\front-door-edge-cache.ps1 -Remove             # delete the caching route only, then purge /static/* and /images/*
#   .\infra\front-door-edge-cache.ps1 -Purge -Ref <ref>   # a withdrawn work: purge /images/<ref>/* from every edge (up to 10 minutes)
#   .\infra\front-door-edge-cache.ps1 -Purge -Static      # after a visitor deploy that changes visitor.css or visitor.js
# Every mode first reads the whole profile and STOPS, changing nothing, on anything front-door.ps1 did not make: another endpoint,
# route, origin group or origin, a custom domain, a rule set (rules override a route's caching), another security policy, a
# diagnostic setting (no edge logs), or a pages route that caches. An "edge-cache" route that differs from the design below stops
# Apply (-Remove deletes it).
# The design (decisions log 14 Oct 08:05, "Front Door edge caching"; GDPR data map row 15), re-read on Microsoft Learn 15 Oct 2026:
#   - only GET is cacheable: the question is a POST and is never cached (Caching with Azure Front Door, updated 15 Jul 2026)
#   - Cache-Control private / no-cache / no-store are honoured, even against the rules engine - every page carries no-store
# the route sets no cache duration and there is no rule set, so Front Door honours the origin's headers (s-maxage, max-age,
#     Expires): /static/* and /images/<ref>/thumb|large send "public, max-age=86400" (src/visitor/app/main.py) - a day at most.
#     A response without Cache-Control is kept 1-3 days: -Probe reports what the origin sends
#   - Set-Cookie is stripped from a cacheable response; the pictures and page files set none (cookies only on the pages, no-store)
#   - on a caching route Front Door does not forward Accept-Language (nor Accept, Accept-Charset, Vary) to the origin; the page
#     reads Accept-Language to choose its language, which is why the pages stay on the uncached route
#   - query strings ignored: the page asks for /static/visitor.css?v=0.6.9, so ?v=0.6.9 and ?v=0.6.10 are ONE cached file - after
#     a visitor deploy that changes visitor.css or visitor.js run -Purge -Static (deploy-visitor.ps1 does not purge), or visitors
# keep the old file up to a day
# compression at the edge for CSS and JS only (backlog A10; compression needs caching on; files of 1 KB-8 MB; gzip or brotli)
#   - purge: up to 10 minutes to reach every edge; case-insensitive; every query-string variant goes (Purge cache in Azure Front
# Door, updated 24 Jun 2026). Without a purge an edge may keep serving a copy - even while the origin errors. -Purge -Ref first
#     waits until the origin itself refuses the picture (it re-reads permissions every 30 s), or an edge could fetch it again
#   - only pictures the public copy allows ever reach an edge (the origin's has_image gate; rule R1b keeps a photograph of an
#     identifiable person off); no edge logs (no diagnostic setting on the profile - checked, none created)
# Cost: caching adds no fee (cost estimate v1.5); traffic in cents.
# Read on Microsoft Learn on 15 Oct 2026 before going in (az afd = the cdn extension, Azure CLI 2.85.0 or higher):
#   az afd profile show | endpoint list, purge | custom-domain list | origin-group list | origin list | rule-set list |
#   security-policy list | route list, show, delete; az rest (PUT of the route - Routes - Create, Microsoft.Cdn API 2025-04-15);
#   az monitor diagnostic-settings list; az containerapp show (the app's address); az account show; AZURE_EXTENSION_* (CLI
# configuration). The route goes in as a JSON file through az rest, as front-door.ps1 does for the WAF: the CLI's nested
# cache-configuration shorthand passed by Windows PowerShell 5.1 through az.cmd is untested here; a JSON file is not.
param([switch]$Probe, [switch]$Apply, [switch]$Remove, [switch]$Purge, [string]$Ref = "", [switch]$Static,
      [string]$Profile = "afd-museum-demo-frc", [string]$Endpoint = "fde-museum-demo", [string]$App = "ca-visitor-museum-demo-frc",
      [string]$Rg = "rg-museum-demo", [string]$Route = "edge-cache")
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"                              # Windows PowerShell 5.1: no progress bar on each web request
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$env:AZURE_EXTENSION_USE_DYNAMIC_INSTALL = "yes_without_prompt"      # az afd: the cdn extension installs without a question
$env:AZURE_EXTENSION_RUN_AFTER_DYNAMIC_INSTALL = "true"              # ... and the command that needed it still runs
$sub        = "00000000-0000-0000-0000-000000000000"
$cdnApi     = "2025-04-15"         # Microsoft.Cdn routes (Routes - Create) - Microsoft Learn, read 15 Oct 2026
$og         = "og-visitor"         # front-door.ps1's names: origin group, origin, pages route, security policy, WAF policy
$origin     = "visitor-app"
$pagesRoute = "visitor"
$sp         = "sp-visitor"
$waf        = "wafmuseumdemo"
$patterns   = @("/static/*", "/images/*")
$compress   = @("text/css", "text/javascript", "application/javascript")   # the stylesheet and the script (served as either JS type)
$probeRef   = "edge-cache-probe"   # a work reference that does not exist: what the origin answers for a missing picture

$chosen = @()
if ($Probe)  { $chosen += "Probe" }
if ($Apply)  { $chosen += "Apply" }
if ($Remove) { $chosen += "Remove" }
if ($Purge)  { $chosen += "Purge" }
if ($chosen.Count -gt 1) { Write-Host "Choose one of -Probe, -Apply, -Remove, -Purge." -ForegroundColor Red; exit 1 }
$mode = "Probe"
if ($chosen.Count -eq 1) { $mode = $chosen[0] }
if ($mode -ne "Purge" -and ($Ref -or $Static)) { Write-Host "-Ref and -Static go with -Purge only." -ForegroundColor Red; exit 1 }
if ($mode -eq "Purge" -and -not $Ref -and -not $Static) { Write-Host "-Purge needs -Ref <work reference> (a withdrawn work) or -Static (page files)." -ForegroundColor Red; exit 1 }
if ($Ref -and ($Ref -notmatch '^[A-Za-z0-9._-]{1,64}$' -or $Ref -match '^\.+$')) {
    Write-Host "'$Ref' is not a work reference as the picture route accepts it (letters, digits, . _ -; up to 64) - nothing done." -ForegroundColor Red; exit 1
}

function Read-Az([string[]]$cmd, [string]$what, [switch]$Soft) {
    # read-only; quiet on purpose: under Windows PowerShell 5.1 an az message on stderr would otherwise end the script
    $old = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    $out = az @cmd --only-show-errors -o json 2>&1
    $code = $LASTEXITCODE
    $ErrorActionPreference = $old
    if ($code -ne 0 -and $Soft) { return }
    if ($code -ne 0) {
        Write-Host "STOPPED reading $what - nothing was changed. The CLI said:" -ForegroundColor Red
        @($out) | ForEach-Object { Write-Host ("  " + $_) -ForegroundColor Red }
        exit 1
    }
    $text = (@($out) | Where-Object { $_ -isnot [System.Management.Automation.ErrorRecord] }) -join "`n"
    if ([string]::IsNullOrWhiteSpace($text)) { return }
    return ($text | ConvertFrom-Json)
}
function Read-Tsv([string[]]$cmd, [string]$what) {
    $old = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    $out = az @cmd --only-show-errors -o tsv 2>&1
    $code = $LASTEXITCODE
    $ErrorActionPreference = $old
    if ($code -ne 0) {
        Write-Host "STOPPED reading $what - nothing was changed. The CLI said:" -ForegroundColor Red
        @($out) | ForEach-Object { Write-Host ("  " + $_) -ForegroundColor Red }
        exit 1
    }
    return ((@($out) | Where-Object { $_ -isnot [System.Management.Automation.ErrorRecord] }) -join "").Trim()
}
function Must([string]$what) {
    if ($LASTEXITCODE -ne 0) { Write-Host "STOPPED at: $what - nothing after it ran. Keep this window; a second run carries on." -ForegroundColor Red; exit 1 }
}
function Put-Arm([string]$id, [string]$api, [string]$json, [string]$what) {
    $tmp = Join-Path $env:TEMP ("afd-" + [guid]::NewGuid().ToString() + ".json")
    [System.IO.File]::WriteAllText($tmp, $json)
    az rest --method put --url "${id}?api-version=$api" --body "@$tmp" --output none
    $code = $LASTEXITCODE
    Remove-Item $tmp -ErrorAction SilentlyContinue
    if ($code -ne 0) { Write-Host "STOPPED at: $what - nothing after it ran. Keep this window; a second run carries on." -ForegroundColor Red; exit 1 }
}
function P($o, [string]$name) {
    # a property as the CLI shows it (flattened) or as ARM returns it (under "properties")
    if ($null -eq $o) { return $null }
    if ($o.PSObject.Properties[$name]) { return $o.$name }
    $inner = $o.PSObject.Properties["properties"]
    if ($inner -and $null -ne $inner.Value -and $inner.Value.PSObject.Properties[$name]) { return $inner.Value.$name }
    return $null
}
function PA($o, [string]$name) {
    # the same, always as an array (never $null, never one unrolled item)
    $v = P $o $name
    $list = @()
    foreach ($x in @($v)) { if ($null -ne $x) { $list += $x } }
    return ,$list
}
function SameSet($a, $b) {
    # case-insensitive, order-insensitive (Front Door's path patterns are case-insensitive - Learn, route matching)
    $x = @(@($a) | Where-Object { $null -ne $_ } | ForEach-Object { ([string]$_).ToLowerInvariant() } | Sort-Object -Unique)
    $y = @(@($b) | Where-Object { $null -ne $_ } | ForEach-Object { ([string]$_).ToLowerInvariant() } | Sort-Object -Unique)
    if ($x.Count -ne $y.Count) { return $false }
    for ($i = 0; $i -lt $x.Count; $i++) { if ($x[$i] -ne $y[$i]) { return $false } }
    return $true
}
function EndsWithName([string]$id, [string]$tail) { return ([string]$id).ToLowerInvariant().EndsWith($tail.ToLowerInvariant()) }
$script:issues = New-Object System.Collections.ArrayList
function Unknown([string]$text) { [void]$script:issues.Add($text); Write-Host ("  UNKNOWN  " + $text) -ForegroundColor Red }
function Ok([string]$label, [string]$text) { Write-Host ("  {0,-17} {1}" -f $label, $text) }
function HeaderOf($headers, [string]$name) {
    try { if ($headers -and $headers.ContainsKey($name)) { return [string](@($headers[$name]) -join ", ") } } catch { }
    try { $v = $headers[$name]; if ($v) { return [string](@($v) -join ", ") } } catch { }
    return ""
}
function Get-Edge([string]$path, [switch]$Body, [hashtable]$Headers, [string]$Base) {
    # one read-only GET; the status, X-Cache, Cache-Control and whether a cookie is set (never a request body, never a question)
    if (-not $Base) { $Base = "https://$host_" }
    $res = [pscustomobject]@{ path = $path; status = 0; xcache = ""; cc = ""; cookie = $false; body = "" }
    $p = @{ Uri = ($Base + $path); UseBasicParsing = $true; TimeoutSec = 30 }
    if ($Headers) { $p["Headers"] = $Headers }
    try {
        $w = Invoke-WebRequest @p
        $res.status = [int]$w.StatusCode
        $res.xcache = HeaderOf $w.Headers "X-Cache"; $res.cc = HeaderOf $w.Headers "Cache-Control"; $res.cookie = [bool](HeaderOf $w.Headers "Set-Cookie")
        if ($Body) { $res.body = [string]$w.Content }
    } catch {
        $resp = $null
        try { $resp = $_.Exception.Response } catch { $resp = $null }
        if ($resp) {
            try { $res.status = [int]$resp.StatusCode } catch { $res.status = -1 }
            $res.xcache = HeaderOf $resp.Headers "X-Cache"; $res.cc = HeaderOf $resp.Headers "Cache-Control"; $res.cookie = [bool](HeaderOf $resp.Headers "Set-Cookie")
        } else { $res.status = -1 }
    }
    return $res
}
function Show-Edge([string]$label, $r) {
    $x = $r.xcache; if (-not $x) { $x = "-" }
    $c = $r.cc; if (-not $c) { $c = "(none)" }
    $k = ""; if ($r.cookie) { $k = "  + Set-Cookie" }
    Write-Host ("  {0,-44} {1,4}  X-Cache {2,-15} Cache-Control {3}{4}" -f $label, $r.status, $x, $c, $k)
}
function Report-Edge {
    # read-only GETs through Front Door: a page, the stylesheet, one picture the page shows, a picture that does not exist
    $notes = @()
    $page = Get-Edge "/" -Body
    Show-Edge "/  (a page)" $page
    if ($page.status -ne 200) { $notes += "the page answered " + $page.status + " through Front Door" }
    if ($page.cc -notmatch "no-store") { $notes += "the page does not carry no-store - it stays safe only because its route caches nothing" }
    if ($page.xcache -and $page.xcache -notmatch "CONFIG_NOCACHE") { $notes += "the page's X-Cache is " + $page.xcache + " - pages must never be cached: look before anything else" }
    $css = Get-Edge "/static/visitor.css"
    Show-Edge "/static/visitor.css" $css
    $pic = $null
    $refs = @()
    if ($page.body) { foreach ($m in [regex]::Matches($page.body, '/images/([A-Za-z0-9._-]{1,64})/thumb')) { $refs += $m.Groups[1].Value } }
    if ($refs.Count -gt 0) { $pic = Get-Edge ("/images/" + $refs[0] + "/thumb"); Show-Edge ("/images/" + $refs[0] + "/thumb") $pic }
    else { $notes += "no picture found on the page to check" }
    $miss = Get-Edge "/images/$probeRef/thumb"
    Show-Edge "/images/$probeRef/thumb  (no such work)" $miss
    foreach ($f in @($css, $pic)) {
        if ($null -eq $f -or $f.status -ne 200) { continue }
        if ($f.cc -notmatch "max-age|s-maxage") { $notes += $f.path + " carries no max-age: Front Door would keep it 1-3 days (Learn)" }
        if ($f.cc -match "no-store|private|no-cache") { $notes += $f.path + " is marked '" + $f.cc + "' - Front Door will not cache it" }
        if ($f.cookie) { $notes += $f.path + " sets a cookie - Front Door strips Set-Cookie from a cacheable response; the origin should send none" }
    }
    if ($css.status -ne 200) { $notes += "/static/visitor.css answered " + $css.status }
    if ($miss.status -eq 404 -and $miss.cc -notmatch "no-store") {
        $notes += "a missing picture's 404 carries no 'no-store'. Learn does not say whether Front Door keeps a 404; if it does, with no lifetime it keeps it 1-3 days. The fix is the origin's (the image headers, visitor app): Cache-Control: no-store on that 404"
    }
    if ($notes.Count -eq 0) { Write-Host "  the origin's headers are as the design expects" }
    foreach ($n in $notes) { Write-Host ("  NOTE  " + $n) -ForegroundColor Yellow }
}
function Purge-Path([string]$path) {
    Write-Host ("  purge https://{0}{1}" -f $host_, $path)
    az afd endpoint purge -g $Rg --profile-name $Profile --endpoint-name $Endpoint --domains $host_ --content-paths $path --output none
    Must "the purge of $path"
}
function CacheRouteDiff($r) {
    # what in an existing "edge-cache" route differs from the design (empty = as designed)
    $d = @()
    $pats = PA $r "patternsToMatch"
    if (-not (SameSet $pats $patterns)) { $d += "patterns " + ($pats -join " ") }
    $cc = P $r "cacheConfiguration"
    if ($null -eq $cc) { $d += "caching OFF" }
    else {
        if ((P $cc "queryStringCachingBehavior") -ne "IgnoreQueryString") { $d += "query strings " + (P $cc "queryStringCachingBehavior") }
        $cs = P $cc "compressionSettings"
        $types = PA $cs "contentTypesToCompress"
        if (-not (P $cs "isCompressionEnabled")) { $d += "compression off" }
        elseif (-not (SameSet $types $compress)) { $d += "compressed types " + ($types -join " ") }
    }
    if (-not (EndsWithName (P (P $r "originGroup") "id") "/origingroups/$og")) { $d += "another origin group" }
    $protos = PA $r "supportedProtocols"
    if (-not (SameSet $protos @("Http", "Https"))) { $d += "protocols " + ($protos -join " ") }
    if ((P $r "httpsRedirect") -ne "Enabled") { $d += "no redirect to HTTPS" }
    if ((P $r "forwardingProtocol") -ne "HttpsOnly") { $d += "forwarding " + (P $r "forwardingProtocol") }
    if ((P $r "linkToDefaultDomain") -ne "Enabled") { $d += "not on the endpoint's own domain" }
    if ((P $r "enabledState") -ne "Enabled") { $d += "disabled" }
    if ((PA $r "ruleSets").Count -gt 0) { $d += "a rule set" }
    if ((PA $r "customDomains").Count -gt 0) { $d += "a custom domain" }
    if (P $r "originPath") { $d += "origin path " + (P $r "originPath") }
    return ,$d
}

# ------------------------------------------------------------------------------------------------ what is there (every mode)
Write-Host "== Front Door edge caching - $mode =="
if ($mode -eq "Probe") { Write-Host "  read-only: nothing is created, changed or purged" }
$acct = Read-Tsv @("account", "show", "--query", "id") "the signed-in subscription"
if ($acct -ne $sub) { Write-Host "Wrong subscription. Run: az account set --subscription $sub" -ForegroundColor Red; exit 1 }
Ok "subscription" "$sub"
$prof = Read-Az @("afd", "profile", "show", "-g", $Rg, "--profile-name", $Profile) "the Front Door profile $Profile (front-door.ps1 makes it)"
$profId = P $prof "id"
$fdid = P $prof "frontDoorId"
$sku = P (P $prof "sku") "name"
if ($sku -eq "Standard_AzureFrontDoor") { Ok "profile" "$Profile  ($sku)" } else { Unknown ("profile $Profile is $sku - this script is written for Standard_AzureFrontDoor") }

$eps = @(Read-Az @("afd", "endpoint", "list", "-g", $Rg, "--profile-name", $Profile) "the endpoints")
$ep = $null
foreach ($e in $eps) { if ((P $e "name") -eq $Endpoint) { $ep = $e } else { Unknown ("endpoint " + (P $e "name") + " - front-door.ps1 makes one, $Endpoint") } }
if (-not $ep) { Write-Host "STOPPED: no endpoint $Endpoint in $Profile (front-door.ps1 makes it) - nothing changed." -ForegroundColor Red; exit 1 }
$host_ = P $ep "hostName"
$epId = P $ep "id"
Ok "endpoint" "$Endpoint  https://$host_"

$cds = @(Read-Az @("afd", "custom-domain", "list", "-g", $Rg, "--profile-name", $Profile) "the custom domains")
if ($cds.Count -eq 0) { Ok "custom domains" "none (the route and the purge use the endpoint's own domain)" }
foreach ($d in $cds) { Unknown ("custom domain " + (P $d "name") + " (" + (P $d "hostName") + ") - a purge of the endpoint's own domain would not reach it") }

$ogs = @(Read-Az @("afd", "origin-group", "list", "-g", $Rg, "--profile-name", $Profile) "the origin groups")
$ogObj = $null
foreach ($g in $ogs) { if ((P $g "name") -eq $og) { $ogObj = $g } else { Unknown ("origin group " + (P $g "name") + " - front-door.ps1 makes one, $og") } }
if (-not $ogObj) { Write-Host "STOPPED: no origin group $og in $Profile (front-door.ps1 makes it) - nothing changed." -ForegroundColor Red; exit 1 }
$ogId = P $ogObj "id"
$fqdn = Read-Tsv @("containerapp", "show", "-n", $App, "-g", $Rg, "--query", "properties.configuration.ingress.fqdn") "the visitor app $App"
if (-not $fqdn) { Write-Host "STOPPED: the visitor app $App has no address in $Rg - nothing changed." -ForegroundColor Red; exit 1 }
$origins = @(Read-Az @("afd", "origin", "list", "-g", $Rg, "--profile-name", $Profile, "--origin-group-name", $og) "the origins of $og")
if ($origins.Count -eq 0) { Unknown "no origin in $og - front-door.ps1 makes one, $origin -> $fqdn" }
foreach ($o in $origins) {
    $on = P $o "name"; $oh = P $o "hostName"
    if ($on -eq $origin -and $oh -eq $fqdn) { Ok "origin group" "$og - one origin, $origin -> $oh" }
    else { Unknown ("origin $on -> $oh in $og - front-door.ps1 makes one, $origin -> $fqdn") }
}

$rss = @(Read-Az @("afd", "rule-set", "list", "-g", $Rg, "--profile-name", $Profile) "the rule sets")
if ($rss.Count -eq 0) { Ok "rule sets" "none (a rule set's caching would override the route's - Learn)" }
foreach ($r in $rss) { Unknown ("rule set " + (P $r "name") + " - rules override a route's caching (Learn)") }

$sps = @(Read-Az @("afd", "security-policy", "list", "-g", $Rg, "--profile-name", $Profile) "the security policies")
$spOk = $false
foreach ($s in $sps) {
    $pars = P $s "parameters"
    $wafRef = [string](P (P $pars "wafPolicy") "id")
    $covers = $false
    foreach ($a in (PA $pars "associations")) {
        $onDomain = $false
        foreach ($dm in (PA $a "domains")) { if (([string](P $dm "id")).ToLowerInvariant() -eq ([string]$epId).ToLowerInvariant()) { $onDomain = $true } }
        if ($onDomain -and (SameSet (PA $a "patternsToMatch") @("/*"))) { $covers = $true }
    }
    if ((P $s "name") -eq $sp -and (EndsWithName $wafRef "/$waf") -and $covers) { $spOk = $true; Ok "WAF" "$sp -> $waf on the endpoint's domain, /* (it covers the new route too)" }
    else { Unknown ("security policy " + (P $s "name") + " -> " + $wafRef + " - front-door.ps1 makes one, $sp -> $waf on the endpoint's domain, /*") }
}
if (-not $spOk -and $sps.Count -eq 0) { Unknown "no security policy - front-door.ps1 links $waf to the endpoint's domain ($sp)" }

$diagRaw = @(Read-Az @("monitor", "diagnostic-settings", "list", "--resource", $profId) "the profile's diagnostic settings")
$diags = $diagRaw
if ($diagRaw.Count -eq 1 -and $diagRaw[0].PSObject.Properties["value"]) { $diags = @($diagRaw[0].value | Where-Object { $null -ne $_ }) }
if ($diags.Count -eq 0) { Ok "edge logs" "none (no diagnostic setting on the profile)" }
foreach ($g in $diags) { Unknown ("diagnostic setting " + (P $g "name") + " on the profile - the design keeps no edge logs") }

$routes = @(Read-Az @("afd", "route", "list", "-g", $Rg, "--profile-name", $Profile, "--endpoint-name", $Endpoint) "the routes")
$pages = $null; $cache = $null
foreach ($r in $routes) {
    $rn = P $r "name"
    if ($rn -eq $pagesRoute) { $pages = $r }
    elseif ($rn -eq $Route) { $cache = $r }
    else { Unknown ("route $rn (" + ((PA $r "patternsToMatch") -join " ") + ") - front-door.ps1 makes one, $pagesRoute") }
}
if (-not $pages) { Unknown "no route $pagesRoute (the pages, /*, uncached) - front-door.ps1 step 3 makes it" }
else {
    $why = @()
    $pp = PA $pages "patternsToMatch"
    if (-not (SameSet $pp @("/*"))) { $why += "patterns " + ($pp -join " ") }
    if ($null -ne (P $pages "cacheConfiguration")) { $why += "it CACHES" }
    if (-not (EndsWithName (P (P $pages "originGroup") "id") "/origingroups/$og")) { $why += "another origin group" }
    if ((PA $pages "ruleSets").Count -gt 0) { $why += "a rule set" }
    if ((PA $pages "customDomains").Count -gt 0) { $why += "a custom domain" }
    if ($why.Count -eq 0) { Ok "route $pagesRoute" "/* - caching OFF (the pages, /ask and everything else)" }
    else { Unknown ("route $pagesRoute differs from front-door.ps1: " + ($why -join "; ")) }
}
$cacheState = "absent"
if ($cache) {
    $diff = CacheRouteDiff $cache
    if ($diff.Count -eq 0) { $cacheState = "as designed"; Ok "route $Route" (($patterns -join " ") + " - caching ON, as designed") }
    else { $cacheState = "differs"; Write-Host ("  DIFFERS  route $Route from the design: " + ($diff -join "; ")) -ForegroundColor Red }
}
else { Ok "route $Route" "absent - Front Door caches nothing" }

$routeId = "/subscriptions/$sub/resourceGroups/$Rg/providers/Microsoft.Cdn/profiles/$Profile/afdEndpoints/$Endpoint/routes/$Route"
$patJson = ($patterns | ForEach-Object { '"' + $_ + '"' }) -join ", "
$typJson = ($compress | ForEach-Object { '"' + $_ + '"' }) -join ", "
$routeJson = @"
{
  "properties": {
    "originGroup": { "id": "$ogId" },
    "patternsToMatch": [ $patJson ],
    "supportedProtocols": [ "Http", "Https" ],
    "httpsRedirect": "Enabled",
    "forwardingProtocol": "HttpsOnly",
    "linkToDefaultDomain": "Enabled",
    "enabledState": "Enabled",
    "cacheConfiguration": {
      "queryStringCachingBehavior": "IgnoreQueryString",
      "compressionSettings": { "isCompressionEnabled": true, "contentTypesToCompress": [ $typJson ] }
    }
  }
}
"@
$purgeCmd = "az afd endpoint purge -g $Rg --profile-name $Profile --endpoint-name $Endpoint --domains $host_ --content-paths"

# ------------------------------------------------------------------------------------------------ -Probe: report, change nothing
if ($mode -eq "Probe") {
    Write-Host "== Through Front Door now (read-only GETs) =="
    Report-Edge
    if ($cacheState -eq "absent") {
        Write-Host "== -Apply WOULD create one route, $Route (nothing else changes) =="
        Write-Host "  az rest --method put --url ${routeId}?api-version=$cdnApi --body @<a temporary file holding:>"
        $routeJson -split "`n" | ForEach-Object { Write-Host ("    " + $_.TrimEnd()) }
        Write-Host "  then: wait for provisioning; wait up to 10 minutes for the edges (Learn); check through Front Door that"
        Write-Host "  /static/visitor.css is cached (X-Cache TCP_MISS, then TCP_HIT) and a page is not (X-Cache CONFIG_NOCACHE)"
    }
    elseif ($cacheState -eq "as designed") { Write-Host "== -Apply would change nothing: $Route is already as designed ==" }
    else { Write-Host "== -Apply would STOP: $Route differs from the design (-Remove deletes it; then -Apply) ==" -ForegroundColor Red }
    Write-Host "== -Remove would: delete $Route (if present), then purge /static/* and /images/* =="
    Write-Host "== -Purge would run, one path per command (up to 10 minutes to reach every edge): =="
    Write-Host "  -Ref <ref>: check that the origin refuses /images/<ref>/thumb and /large, then  $purgeCmd /images/<ref>/*"
    Write-Host "  -Static:    $purgeCmd /static/*"
    if ($script:issues.Count -gt 0) {
        Write-Host ("== -Apply, -Remove and -Purge would STOP: {0} unknown item(s) above - Front Door is not as front-door.ps1 left it ==" -f $script:issues.Count) -ForegroundColor Red
        exit 1
    }
    Write-Host "== nothing unknown: -Apply may run when Alex decides (decision 15) =="
    exit 0
}

# ------------------------------------------------------------------------------------------------ every change stops on the unknown
if ($script:issues.Count -gt 0) {
    Write-Host ("STOPPED: {0} unknown item(s) above - nothing was changed or purged. Front Door is not as front-door.ps1 left it; Alex decides." -f $script:issues.Count) -ForegroundColor Red
    if ($mode -eq "Purge") {
        Write-Host "If a withdrawn work's pictures must go now: purge every domain listed above by hand, after checking, e.g." -ForegroundColor Yellow
        Write-Host "  $purgeCmd /images/<ref>/*" -ForegroundColor Yellow
    }
    exit 1
}

# ------------------------------------------------------------------------------------------------ -Apply
if ($mode -eq "Apply") {
    if ($cacheState -eq "differs") { Write-Host "STOPPED: route $Route differs from the design (above) - nothing changed. -Remove deletes it; then -Apply." -ForegroundColor Red; exit 1 }
    if ($cacheState -eq "absent") {
        Write-Host "== 1. the caching route $Route - $($patterns -join ' ') only (the pages stay on $pagesRoute, uncached) =="
        Put-Arm $routeId $cdnApi $routeJson "the caching route $Route"
        $ps = ""; $made = $null
        for ($i = 0; $i -lt 18; $i++) {
            $made = Read-Az @("afd", "route", "show", "-g", $Rg, "--profile-name", $Profile, "--endpoint-name", $Endpoint, "--route-name", $Route) "the new route" -Soft
            $ps = P $made "provisioningState"
            if ($ps -eq "Succeeded" -or $ps -eq "Failed") { break }
            Start-Sleep -Seconds 10
        }
        Write-Host ("  provisioning {0}; deployment {1}" -f $ps, (P $made "deploymentStatus"))
        if ($ps -ne "Succeeded") { Write-Host "STOPPED: the route was sent but reads '$ps', not Succeeded - check with -Probe in a few minutes." -ForegroundColor Red; exit 1 }
        $diff = CacheRouteDiff $made
        if ($diff.Count -gt 0) { Write-Host ("STOPPED: the route reads back differently: " + ($diff -join "; ") + " - -Remove it and keep this window.") -ForegroundColor Red; exit 1 }
    }
    else { Write-Host "== 1. $Route is already as designed - nothing to change ==" }
    Write-Host "== 2. wait for the edges (configuration changes take up to 10 minutes - Learn) =="
    $seen = ""
    for ($i = 0; $i -lt 26; $i++) {
        $c = Get-Edge "/static/visitor.css"
        if ($c.xcache -and $c.xcache -notmatch "CONFIG_NOCACHE") { $seen = $c.xcache; break }
        Start-Sleep -Seconds 30
    }
    if (-not $seen) { Write-Host "  this machine's edge still answers CONFIG_NOCACHE after 13 minutes - run -Probe again later" -ForegroundColor Yellow }
    elseif ($seen -match "PRIVATE_NOSTORE") { Write-Host "  X-Cache $seen - the origin marks the file private or no-store, so nothing is cached: look at the origin's headers" -ForegroundColor Yellow }
    else { Write-Host "  /static/visitor.css: X-Cache $seen - the caching route answers" }
    Write-Host "== 3. through Front Door now =="
    Report-Edge
    Write-Host ""
    Write-Host "Edge caching ON for $($patterns -join ' ') on https://$host_ - the pages, /ask and everything else stay uncached."
    Write-Host "From now on:"
    Write-Host "  - a withdrawn work:  .\infra\front-door-edge-cache.ps1 -Purge -Ref <ref>   (until the publishing sequence purges by itself)"
    Write-Host "  - after a visitor deploy that changes visitor.css or visitor.js:  .\infra\front-door-edge-cache.ps1 -Purge -Static"
    Write-Host "  - off again:  .\infra\front-door-edge-cache.ps1 -Remove"
    Write-Host "  - the records: GDPR data map row 15 (proposed -> on), environment section 3 (the Front Door row), the decisions log"
    exit 0
}

# ------------------------------------------------------------------------------------------------ -Remove
if ($mode -eq "Remove") {
    if ($cacheState -eq "absent") { Write-Host "nothing to remove: no route $Route - Front Door caches nothing"; exit 0 }
    Write-Host "== removing route $Route (the pages' route $pagesRoute, the origin and the WAF stay) =="
    az afd route delete -g $Rg --profile-name $Profile --endpoint-name $Endpoint --route-name $Route --yes --output none
    Must "deleting the route $Route"
    Write-Host "  removed - $($patterns -join ' ') go through $pagesRoute again, uncached"
    Write-Host "== purging what the edges still hold (up to 10 minutes - Learn) =="
    foreach ($path in $patterns) { Purge-Path $path }
    Write-Host "done - record it: GDPR data map row 15, environment section 3, the decisions log"
    exit 0
}

# ------------------------------------------------------------------------------------------------ -Purge
if ($Ref) {
    Write-Host "== 1. does the origin itself still serve $Ref's pictures? (the page re-reads permissions every 30 s) =="
    # straight to the container app with the lock header the edge sends (X-Azure-FDID = this profile's id; src/visitor/app/main.py):
    # if the origin still served the picture, an edge could fetch it again right after the purge. Read-only GETs; the id is not shown.
    if (-not $fdid) { Write-Host "STOPPED: the profile's Front Door id was empty - the origin cannot be asked. Nothing purged." -ForegroundColor Red; exit 1 }
    $lock = @{ "X-Azure-FDID" = $fdid }
    $codes = @()
    for ($i = 0; $i -lt 7; $i++) {
        $codes = @((Get-Edge "/images/$Ref/thumb" -Headers $lock -Base "https://$fqdn").status, (Get-Edge "/images/$Ref/large" -Headers $lock -Base "https://$fqdn").status)
        if (-not ($codes -contains 200)) { break }
        Write-Host ("  the origin still serves it (thumb {0}, large {1}) - waiting 15 s" -f $codes[0], $codes[1])
        Start-Sleep -Seconds 15
    }
    if ($codes -contains 200) {
        Write-Host "STOPPED: after about 90 s the origin still serves $Ref's pictures - its public copy still allows the photograph, so an edge would fetch it again. Nothing purged. Withdraw the work first (the publishing sequence), then run this again." -ForegroundColor Red
        exit 1
    }
    Write-Host ("  origin: thumb {0}, large {1} - not served" -f $codes[0], $codes[1])
    if ($codes -contains 403) { Write-Host "  (403: the origin refused even the profile's id - the edge cannot fetch it either)" -ForegroundColor Yellow }
    if ($codes -contains -1) { Write-Host "  (-1: the origin did not answer this machine - purging anyway; run -Purge -Ref $Ref again in a minute to be sure)" -ForegroundColor Yellow }
}
Write-Host "== 2. purge from every edge (up to 10 minutes; case-insensitive; every query-string variant - Learn) =="
if ($cacheState -eq "absent") { Write-Host "  (no caching route: nothing should be held - purging anyway, it is harmless)" }
if ($Ref) { Purge-Path "/images/$Ref/*" }
if ($Static) { Purge-Path "/static/*" }
Write-Host ("  purge requested at {0} (local time) - every edge within about 10 minutes" -f (Get-Date -Format "HH:mm"))
Write-Host "== 3. through Front Door from here (this machine's nearest edge only) =="
if ($Ref) {
    $e = Get-Edge "/images/$Ref/thumb"
    Show-Edge "/images/$Ref/thumb" $e
    if ($e.status -eq 200) { Write-Host "  this edge still serves it - the purge is still travelling: check again in 10 minutes" -ForegroundColor Yellow }
}
if ($Static) { Show-Edge "/static/visitor.css" (Get-Edge "/static/visitor.css") }
Write-Host "done"
