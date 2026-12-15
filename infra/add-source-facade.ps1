# add-source-facade.ps1 - v1.2.2 (19 Oct 2026: the gateway refuses System.UriKind in expressions - the address is checked with Uri.TryCreate(base, text) after an https:// prefix test) - v1.2.1 (19 Oct 2026: the fetch policy's base-url holds no "//" inside a code block - the gateway read it as a comment and refused the policy) - v1.2 (16 Oct 2026, unit 14, written offline; not yet run) - adds the ONE generic fetch operation for the sources a
# curator adds on the Workbench's Sources page, and its allowed-sites check:
#   /sources/fetch/?source=<id>&url=<address>  ->  the address itself, ONLY if its site is on the allowed-sites list. The list is DATA, not
#   policy: the Workbench serves it (/sources/allowed-sites.json - the sites of the search links on trial or trusted); the gateway reads it
# (named value trace-allowed-sites-url) and keeps it 60 s. Adding a source changes no gateway setting. https only, port 443, one request
#   a second per site, 10 s, nothing over 2 MB, no redirect followed, the key, cookies and logins never forwarded. A site off the list:
#   403; the list unreadable: 503 (fails closed).
#   .\infra\add-source-facade.ps1 -FetchOnly -DryRun    prints every change, makes none (run it first)
#   .\infra\add-source-facade.ps1 -FetchOnly            the generic operation only (the Joconde facade untouched); sets
#                                                        SOURCES_FETCH_VIA_GATEWAY=1 on the host unless -NoHostSwitch
# v1.1
# Adds the external-source FACADE to the gateway (API Management apim2-museum-demo-frc) for the national catalogue (Joconde):
#   /sources/joconde/extract/data/     -> tabular-api.data.gouv.fr .../resources/7e3307c2-.../data/     (the weekly extract: search by title, record by reference)
#   /sources/joconde/extract/profile/  -> tabular-api.data.gouv.fr .../resources/7e3307c2-.../profile/  (the extract's column names)
#   /sources/joconde/notices/joconde/{ref} -> https://api.pop.culture.gouv.fr/notices/joconde/{ref}   (a record newer than the extract)
# v1.1: the search door is data.gouv.fr's tabular API over the Ministry's weekly extract (found: POP's own search service is gone
# since the 2025 rebuild; the Opendatasoft portal is retired) - the former /api/* operation is dropped.
# Why (Trace design note §2a/§2c): the assistants never reach the outside world directly - one gateway, one key, one log; every
# query the assistants make is a logged request; a rate limit protects the public service (60 calls a minute per subscription).
# Adding another source later = copy the block below with another name and backend (one class in src/agents/trace_sources.py,
# one line in its registry, this script's block).
# After this script, switch the agent host to the façade:  SOURCES_VIA_GATEWAY=1  (the script does it unless -NoHostSwitch).
# Run from the laptop (REPO folder) or the dev box, signed in to the right subscription:   .\infra\add-source-facade.ps1
# Safe to run again (every create is an upsert). No "2>$null"; every az call checks its exit code (PowerShell 5.1 lesson).

param([switch]$NoHostSwitch, [switch]$FetchOnly, [switch]$DryRun)

$ErrorActionPreference = "Stop"
$rg      = "rg-museum-demo"
$sub     = "00000000-0000-0000-0000-000000000000"
$apim    = "apim2-museum-demo-frc"
$host_   = "ca-agents-museum-demo-frc"
$wb      = "ca-workbench-museum-demo-frc"                   # v1.2: serves the allowed-sites list
$apiVer  = "2022-08-01"
$base    = "https://management.azure.com/subscriptions/$sub/resourceGroups/$rg/providers/Microsoft.ApiManagement/service/$apim"

function Fail($msg) { Write-Host $msg -ForegroundColor Red; exit 1 }
function PutJson($url, $obj) {
    if ($DryRun) {                                            # v1.2: the dry run prints the change and makes none
        $json = $obj | ConvertTo-Json -Depth 8 -Compress
        Write-Host ("  DRY RUN - would PUT " + $url.Replace($base, "<gateway>") + " (" + $json.Length + " characters)")
        return
    }
    $file = Join-Path $env:TEMP ("facade-" + [guid]::NewGuid().ToString("N") + ".json")
    [System.IO.File]::WriteAllText($file, ($obj | ConvertTo-Json -Depth 8 -Compress), (New-Object System.Text.UTF8Encoding $false))
    az rest --method put --url "${url}?api-version=$apiVer" --body "@$file" --output none
    $rc = $LASTEXITCODE; Remove-Item $file -ErrorAction SilentlyContinue
    if ($rc -ne 0) { Fail "  PUT failed: $url" }
}

Write-Host "== 0. Checks =="
if ($DryRun) { Write-Host "  DRY RUN: nothing will be changed" -ForegroundColor Yellow }
$acct = az account show --query "{name:name, id:id}" -o json | ConvertFrom-Json
if ($acct.id -ne $sub) { Fail "Wrong subscription: $($acct.name). Run: az account set --subscription $sub" }
Write-Host "  subscription $($acct.name); gateway $apim"

# ---- one API per source; path = sources/<name>; subscription required (the same workbench-agents key the model calls use)
$sources = @(
    @{ name = "joconde"; display = "Sources - Joconde (national catalogue)"; search = "https://tabular-api.data.gouv.fr/api/resources/7e3307c2-f2ff-455c-bbca-bb6f11aec7bb"; notices = "https://api.pop.culture.gouv.fr" }
)
if ($FetchOnly) { $sources = @() }                           # v1.2: -FetchOnly leaves the Joconde facade as it is
foreach ($s in $sources) {
    $apiId = "sources-" + $s.name
    Write-Host "== $($s.display) =="
    PutJson "$base/apis/$apiId" @{ properties = @{ displayName = $s.display; path = "sources/" + $s.name; protocols = @("https"); serviceUrl = $s.search;
                                                   subscriptionRequired = $true; subscriptionKeyParameterNames = @{ header = "api-key"; query = "subscription-key" };
                                                   description = "External source facade for the assistants (Trace design note 2a/2c). Every call is logged; 60 calls a minute per subscription." } }
    Write-Host "  api $apiId -> $($s.search)"
    # operation 1: the extract's rows (search by title: ?Titre__contains=... ; one record: ?Reference__exact=...), GET
    PutJson "$base/apis/$apiId/operations/search" @{ properties = @{ displayName = "Extract - rows"; method = "GET"; urlTemplate = "/extract/data/"; description = "The weekly open-data extract: search by what the object is (title) or read one record by its reference" } }
    # operation 1b: the extract's column names (read once per process by the host)
    PutJson "$base/apis/$apiId/operations/profile" @{ properties = @{ displayName = "Extract - columns"; method = "GET"; urlTemplate = "/extract/profile/"; description = "The extract's header (column names)" } }
    # operation 2: one record, served by the other backend
    PutJson "$base/apis/$apiId/operations/notice" @{ properties = @{ displayName = "Notice"; method = "GET"; urlTemplate = "/notices/*";
                                                                     description = "One record by its reference, POP's own path shape (/notices/joconde/{ref}) passed through" } }
    $policySearch = @"
<policies><inbound><base /><rewrite-uri template="/data/" copy-unmatched-params="true" /><rate-limit-by-key calls="60" renewal-period="60" counter-key="@(context.Subscription.Id)" />
<set-header name="User-Agent" exists-action="override"><value>MNAR-Trace/0.1 (Lantern demonstration)</value></set-header>
<set-header name="api-key" exists-action="delete" /></inbound><backend><base /></backend><outbound><base /></outbound><on-error><base /></on-error></policies>
"@
    $policyProfile = @"
<policies><inbound><base /><rewrite-uri template="/profile/" copy-unmatched-params="true" /><rate-limit-by-key calls="60" renewal-period="60" counter-key="@(context.Subscription.Id)" />
<set-header name="User-Agent" exists-action="override"><value>MNAR-Trace/0.1 (Lantern demonstration)</value></set-header>
<set-header name="api-key" exists-action="delete" /></inbound><backend><base /></backend><outbound><base /></outbound><on-error><base /></on-error></policies>
"@
    $policyNotice = @"
<policies><inbound><base /><set-backend-service base-url="$($s.notices)" /><rate-limit-by-key calls="60" renewal-period="60" counter-key="@(context.Subscription.Id)" />
<set-header name="User-Agent" exists-action="override"><value>MNAR-Trace/0.1 (Lantern demonstration)</value></set-header>
<set-header name="api-key" exists-action="delete" /></inbound><backend><base /></backend><outbound><base /></outbound><on-error><base /></on-error></policies>
"@
    PutJson "$base/apis/$apiId/operations/search/policies/policy" @{ properties = @{ format = "rawxml"; value = $policySearch } }
    PutJson "$base/apis/$apiId/operations/profile/policies/policy" @{ properties = @{ format = "rawxml"; value = $policyProfile } }
    PutJson "$base/apis/$apiId/operations/notice/policies/policy" @{ properties = @{ format = "rawxml"; value = $policyNotice } }
    Write-Host "  operations extract/data, extract/profile and notices/* with rate limit 60/min; the key never leaves the gateway"
}

# ---- v1.2 (unit 14): the ONE generic fetch operation for the sources added on the Sources page
Write-Host "== Sources - generic fetch (the allowed-sites list is data, served by the Workbench) =="
$fqdn = az containerapp show -n $wb -g $rg --query "properties.configuration.ingress.fqdn" -o tsv
if ($LASTEXITCODE -ne 0 -or -not $fqdn) { Fail "  Could not read the Workbench's address ($wb)." }
$listUrl = "https://" + $fqdn + "/sources/allowed-sites.json"
Write-Host "  the list: $listUrl"
PutJson "$base/namedValues/trace-allowed-sites-url" @{ properties = @{ displayName = "trace-allowed-sites-url"; value = $listUrl; secret = $false } }
PutJson "$base/apis/sources-fetch" @{ properties = @{ displayName = "Sources - generic fetch (added sources)"; path = "sources/fetch"; protocols = @("https");
                                                       serviceUrl = "https://example.invalid"; subscriptionRequired = $true;
                                                       subscriptionKeyParameterNames = @{ header = "api-key"; query = "subscription-key" };
                                                       description = "One generic fetch for the research sources added on the Workbench's Sources page (unit 14). Only the sites on the allowed-sites list (data, served by the Workbench) are fetched; one request a second per site." } }
PutJson "$base/apis/sources-fetch/operations/fetch" @{ properties = @{ displayName = "Fetch"; method = "GET"; urlTemplate = "/";
                                                                       description = "GET ?source=<id>&url=<https address> - the address, if its site is on the allowed-sites list" } }
$policyFetch = @"
<policies>
  <inbound>
    <base />
    <set-variable name="target" value="@(context.Request.Url.Query.GetValueOrDefault(&quot;url&quot;, &quot;&quot;))" />
    <cache-lookup-value key="trace-allowed-sites" variable-name="allowed" caching-type="internal" />
    <choose>
      <when condition="@(!context.Variables.ContainsKey(&quot;allowed&quot;))">
        <send-request mode="new" response-variable-name="allowedResponse" timeout="5" ignore-error="true">
          <set-url>{{trace-allowed-sites-url}}</set-url>
          <set-method>GET</set-method>
        </send-request>
        <set-variable name="allowed" value="@{ var r = context.Variables.ContainsKey(&quot;allowedResponse&quot;) ? (IResponse)context.Variables[&quot;allowedResponse&quot;] : null; if (r == null || r.StatusCode != 200) { return &quot;&quot;; } return r.Body.As&lt;string&gt;(); }" />
        <choose>
          <when condition="@(((string)context.Variables[&quot;allowed&quot;]).Length &gt; 0)">
            <cache-store-value key="trace-allowed-sites" value="@((string)context.Variables[&quot;allowed&quot;])" duration="60" caching-type="internal" />
          </when>
        </choose>
      </when>
    </choose>
    <set-variable name="verdict" value="@{ Uri u; var t = (string)context.Variables[&quot;target&quot;]; var https = Uri.UriSchemeHttps + Uri.SchemeDelimiter; if (string.IsNullOrEmpty(t) || !t.StartsWith(https) || !Uri.TryCreate(new Uri(https + &quot;base.invalid&quot;), t, out u)) { return &quot;https&quot;; } if (u.Scheme != &quot;https&quot; || !u.IsDefaultPort || !string.IsNullOrEmpty(u.UserInfo)) { return &quot;https&quot;; } var doc = (string)context.Variables[&quot;allowed&quot;]; if (string.IsNullOrEmpty(doc)) { return &quot;unavailable&quot;; } var sites = JObject.Parse(doc)[&quot;sites&quot;] as JArray; if (sites == null) { return &quot;unavailable&quot;; } var host = u.Host.ToLowerInvariant(); foreach (var s in sites) { if ((string)s == host) { return &quot;ok&quot;; } } return &quot;not_allowed&quot;; }" />
    <choose>
      <when condition="@((string)context.Variables[&quot;verdict&quot;] == &quot;unavailable&quot;)">
        <return-response><set-status code="503" reason="Allowed-sites list unavailable" /></return-response>
      </when>
      <when condition="@((string)context.Variables[&quot;verdict&quot;] != &quot;ok&quot;)">
        <return-response><set-status code="403" reason="Site not allowed" /></return-response>
      </when>
    </choose>
    <rate-limit-by-key calls="1" renewal-period="1" counter-key="@(&quot;trace-site-&quot; + new Uri((string)context.Variables[&quot;target&quot;]).Host)" />
    <set-backend-service base-url="@(Uri.UriSchemeHttps + Uri.SchemeDelimiter + new Uri((string)context.Variables[&quot;target&quot;]).Host)" />
    <rewrite-uri template="@(new Uri((string)context.Variables[&quot;target&quot;]).PathAndQuery)" copy-unmatched-params="false" />
    <set-header name="User-Agent" exists-action="override"><value>MNAR-Trace/0.2 (provenance research assistant)</value></set-header>
    <set-header name="api-key" exists-action="delete" />
    <set-header name="Cookie" exists-action="delete" />
    <set-header name="Authorization" exists-action="delete" />
  </inbound>
  <backend>
    <forward-request timeout="10" follow-redirects="false" />
  </backend>
  <outbound>
    <base />
    <set-header name="Set-Cookie" exists-action="delete" />
    <choose>
      <when condition="@{ int n; return int.TryParse(context.Response.Headers.GetValueOrDefault(&quot;Content-Length&quot;, &quot;0&quot;), out n) &amp;&amp; n &gt; 2000000; }">
        <return-response><set-status code="413" reason="Too large" /></return-response>
      </when>
    </choose>
  </outbound>
  <on-error>
    <base />
  </on-error>
</policies>
"@
PutJson "$base/apis/sources-fetch/operations/fetch/policies/policy" @{ properties = @{ format = "rawxml"; value = $policyFetch } }
Write-Host "  operation sources/fetch: allowed sites from the Workbench (kept 60 s), https only, 1 request/s per site, 10 s, 2 MB, no redirects"
Write-Host "  dev box:  `$k = az keyvault secret show --vault-name kv-museum-demo-frc --name apim-subscription-key --query value -o tsv"
Write-Host "  dev box:  Invoke-WebRequest -Uri 'https://$apim.azure-api.net/sources/fetch/?source=test&url=https://example.org/' -Headers @{ 'api-key' = `$k }   (a site off the list: 403)"
if ($FetchOnly) {
    if ($NoHostSwitch -or $DryRun) { Write-Host "  host not switched (-NoHostSwitch or -DryRun)"; Write-Host "done."; exit 0 }
    Write-Host "== Switch the agent host's added sources to the gateway (new revision, ~1 minute) =="
    az containerapp update -n $host_ -g $rg --set-env-vars "SOURCES_FETCH_VIA_GATEWAY=1" --output none
    if ($LASTEXITCODE -ne 0) { Fail "  Could not set SOURCES_FETCH_VIA_GATEWAY on $host_ - the operation exists; set it by hand." }
    Write-Host "  SOURCES_FETCH_VIA_GATEWAY=1 set on $host_ (0 = straight to the site, with the same list checked in code)"
    Write-Host "done. Record the operation in docs/environment.md (section 3, the gateway row) with today's date."
    exit 0
}
Write-Host "== Probe through the gateway (the workbench-agents key from Key Vault is on the dev box only; run this part there) =="
Write-Host "  dev box:  `$k = az keyvault secret show --vault-name kv-museum-demo-frc --name apim-subscription-key --query value -o tsv"
Write-Host "  dev box:  Invoke-RestMethod -Uri 'https://$apim.azure-api.net/sources/joconde/extract/data/?Titre__contains=Lion+au+serpent&page_size=2' -Headers @{ 'api-key' = `$k }"
Write-Host "  dev box:  Invoke-RestMethod -Uri 'https://$apim.azure-api.net/sources/joconde/notices/joconde/000SC011019' -Headers @{ 'api-key' = `$k } | Select-Object REF, TICO"

if (-not $NoHostSwitch -and -not $DryRun) {
    Write-Host "== Switch the agent host to the facade (new revision, ~1 minute) =="
    az containerapp update -n $host_ -g $rg --set-env-vars "SOURCES_VIA_GATEWAY=1" --output none
    if ($LASTEXITCODE -ne 0) { Fail "  Could not set SOURCES_VIA_GATEWAY on $host_ - the facade exists; set it by hand." }
    Write-Host "  SOURCES_VIA_GATEWAY=1 set on $host_ (set it to 0 to go direct again)"
}
Write-Host "done. Record the facade in docs/environment.md (section 3, the gateway row) with today's date."
