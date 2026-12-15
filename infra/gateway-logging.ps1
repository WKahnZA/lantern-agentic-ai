<#
gateway-logging.ps1 - v1.0 (12 Oct 2026, night build) - the gateway's calls in Application Insights.
v1.1 (21 Oct 2026, unit 24b - tracker F-01, F-14): the read-only check also shows each diagnostic's trace headers
(httpCorrelationProtocol). W3C lets the gateway continue the caller's trace from its traceparent header; Legacy or None
makes it start a trace of its own. -Apply already sets W3C on the models API's own diagnostic (it wins over All APIs).
v1.2 (22 Oct 2026, unit 24c - F-01 live: the gateway's records of the guide's calls were in traces of their own): -Apply also
sets W3C on the All APIs diagnostic when one exists and says otherwise - only its trace headers change, every other setting is
written back as read. Whether the gateway continues a trace it is given is measured by eval\gateway_trace_probe.py (one call
with a known traceparent): run it before and after -Apply.

Why: the operator workbook's gateway charts ("Calls per 5 minutes by outcome", the tokens tile) came back empty on
12 Oct. They read the gateway's requests from Application Insights, and that logging was never confirmed after the
gateway was built on 28 Sept. Two things must both exist (Microsoft Learn, "Integrate Azure API Management with
Application Insights", read 12 Oct): a LOGGER (the connection to appi-museum-demo-frc) and a DIAGNOSTIC named
"applicationinsights" on the API (or on All APIs) that points at it. The token metric of the
azure-openai-emit-token-metric policy also needs "metrics": true on that diagnostic.

Run on the LAPTOP, in the REPO folder:
  .\infra\gateway-logging.ps1           read-only: the logger, the diagnostics, and what reached the log in 24 hours
  .\infra\gateway-logging.ps1 -Apply    switches on request logging for the models API (see below), reads it back
  .\infra\gateway-logging.ps1 -Remove   removes the models API's own diagnostic again (the logger is kept)

What -Apply sets on the models API: every call logged (sampling 100 %), errors always, W3C trace headers,
custom metrics on, the client IP NOT logged, and NO headers and NO message bodies - a visitor's question never
reaches the log. If the gateway has no Application Insights logger yet, -Apply first creates one that signs in
with the gateway's own managed identity (role "Monitoring Metrics Publisher" on appi-museum-demo-frc, resolved by
name before it is granted; the script stops if the name is unknown).
Contract read on Microsoft Learn 12 Oct: Logger - Create Or Update (2024-05-01); Api Diagnostic - Create Or Update
(2024-05-01: loggerId required; If-Match needed when updating). Names checked against docs/environment.md.
PowerShell 5.1 lessons kept: no 2>$null; every exit code read; no '?' straight after a variable name; no '&' in a
URL; JSON bodies written as files without a byte-order mark.
#>
param([switch]$Apply, [switch]$Remove)

$sub       = "00000000-0000-0000-0000-000000000000"
$rg        = "rg-museum-demo"
$apim      = "apim2-museum-demo-frc"
$appi      = "appi-museum-demo-frc"
$workspace = "log-museum-demo-frc"
$role      = "Monitoring Metrics Publisher"
$diagName  = "applicationinsights"
$svc       = "https://management.azure.com/subscriptions/$sub/resourceGroups/$rg/providers/Microsoft.ApiManagement/service/$apim"
$v         = "api-version=2024-05-01"

function Stop-Here([string]$msg) {
    Write-Host "  STOP: $msg" -ForegroundColor Red
    exit 1
}
function Get-Json([string]$url) {
    $raw = az rest --method get --url $url -o json
    if ($LASTEXITCODE -ne 0) { return $null }
    $text = ($raw -join "`n")
    if (-not $text.Trim()) { return $null }
    return ($text | ConvertFrom-Json)
}
function Write-Body([string]$name, [string]$json) {
    $file = Join-Path $env:TEMP $name
    [IO.File]::WriteAllText($file, $json, (New-Object System.Text.UTF8Encoding $false))
    return $file
}
function Show-Diag($d, [string]$where) {
    $p = $d.properties
    $pct = "?"
    if ($p.sampling) { $pct = "$($p.sampling.percentage)" }
    $lg = "$($p.loggerId)".Split("/")[-1]
    $bodies = 0
    foreach ($side in @($p.frontend, $p.backend)) {
        if ($side) {
            foreach ($msg in @($side.request, $side.response)) {
                if ($msg -and $msg.body -and $msg.body.bytes) { $bodies += [int]$msg.body.bytes }
            }
        }
    }
    if ($bodies -gt 0) { $b = "BODIES LOGGED ($bodies bytes)" } else { $b = "no bodies" }
    $corr = "$($p.httpCorrelationProtocol)"
    if (-not $corr) { $corr = "?" }
    Write-Host ("  {0,-10} {1,-20} logger {2,-24} sampling {3,4} %  errors {4,-9}  metrics {5,-5}  {6}  trace headers {7}" -f $where, $d.name, $lg, $pct, "$($p.alwaysLog)", "$($p.metrics)", $b, $corr)
    return $bodies
}

if ($Apply -and $Remove) { Stop-Here "choose -Apply or -Remove, not both" }
if ($Apply) { $mode = "APPLY" } elseif ($Remove) { $mode = "REMOVE" } else { $mode = "READ-ONLY - nothing is changed" }
Write-Host "== The gateway's calls in Application Insights - $mode =="

# 0. signed in, on the right subscription
$current = az account show --query id -o tsv
if ($LASTEXITCODE -ne 0 -or -not $current) { Stop-Here "not signed in to Azure - run az login, then this script again" }
$current = "$current".Trim()
if ($current -ne $sub) { Stop-Here "the CLI is on another subscription - run: az account set --subscription $sub" }
Write-Host "  subscription:  $sub"

# 1. the gateway
$gwJson = az apim show -g $rg -n $apim --query "{id:id, principal:identity.principalId, url:gatewayUrl}" -o json
if ($LASTEXITCODE -ne 0) { Stop-Here "the gateway $apim was not found in $rg" }
$gw = ($gwJson -join "`n") | ConvertFrom-Json
$gwHost = "$($gw.url)".Replace("https://", "").Trim("/")
if (-not $gwHost) { $gwHost = "$apim.azure-api.net" }
Write-Host "  gateway:       $apim  ($gwHost)"

# 2. the Application Insights resource
$aiJson = az resource show -g $rg -n $appi --resource-type "Microsoft.Insights/components" --query "{id:id, ws:properties.WorkspaceResourceId}" -o json
if ($LASTEXITCODE -ne 0) { Stop-Here "the Application Insights resource $appi was not found in $rg" }
$ai = ($aiJson -join "`n") | ConvertFrom-Json
$aiId = "$($ai.id)"
$aiWs = "$($ai.ws)".Split("/")[-1]
Write-Host "  App Insights:  $appi  (writes to workspace $aiWs)"

# 3. the gateway's loggers
$loggers = Get-Json "$svc/loggers?$v"
if ($null -eq $loggers) { Stop-Here "could not list the gateway's loggers" }
$aiLoggers = @($loggers.value | Where-Object { $_.properties.loggerType -eq "applicationInsights" })
Write-Host "== 1. Loggers (the connection to Application Insights) =="
if ($aiLoggers.Count -eq 0) { Write-Host "  none of type applicationInsights" -ForegroundColor Yellow }
$logger = $null
foreach ($l in $aiLoggers) {
    $target = "$($l.properties.resourceId)".Split("/")[-1]
    if (-not $target) { $target = "(no resource id recorded)" }
    if ($l.properties.credentials -and $l.properties.credentials.identityClientId) { $auth = "managed identity" } else { $auth = "key" }
    Write-Host ("  {0,-28} -> {1}  ({2})" -f $l.name, $target, $auth)
    if ("$($l.properties.resourceId)" -ieq $aiId) { $logger = $l }
}
if (-not $logger -and $aiLoggers.Count -gt 0) { $logger = $aiLoggers[0] }

# 4. the models API
$apis = Get-Json "$svc/apis?$v"
if ($null -eq $apis) { Stop-Here "could not list the gateway's APIs" }
$models = @($apis.value | Where-Object { $_.properties.path -eq "models" -and "$($_.name)" -notmatch ";rev=" })
if ($models.Count -eq 0) { Stop-Here "no API with the path 'models' on the gateway" }
$apiName = "$($models[0].name)"
Write-Host "== 2. Diagnostics (what is logged, and where) =="
Write-Host "  models API:    $apiName"

# 5. diagnostics - All APIs, then the models API's own
$svcDiags = Get-Json "$svc/diagnostics?$v"
$apiDiags = Get-Json "$svc/apis/$apiName/diagnostics?$v"
if ($null -eq $svcDiags -or $null -eq $apiDiags) { Stop-Here "could not read the diagnostics" }
$svcAi = $null
$apiAi = $null
foreach ($d in @($svcDiags.value)) {
    if ($d) { $null = Show-Diag $d "All APIs"; if ($d.name -eq $diagName) { $svcAi = $d } }
}
foreach ($d in @($apiDiags.value)) {
    if ($d) { $null = Show-Diag $d "models"; if ($d.name -eq $diagName) { $apiAi = $d } }
}
if (-not $svcDiags.value -and -not $apiDiags.value) { Write-Host "  no diagnostics at all" -ForegroundColor Yellow }
if ($apiAi) { $eff = $apiAi; $effWhere = "the models API's own setting" } elseif ($svcAi) { $eff = $svcAi; $effWhere = "the All APIs setting" } else { $eff = $null; $effWhere = "" }
$on = $false; $metricsOn = $false; $bodiesLogged = $false
if ($eff) {
    $pct = 0
    if ($eff.properties.sampling) { $pct = [double]$eff.properties.sampling.percentage }
    $on = ($pct -gt 0)
    $metricsOn = ("$($eff.properties.metrics)" -eq "True")
    $bodiesLogged = ((Show-Diag $eff "in force") -gt 0)
}
if ($on) { $state = "ON ($effWhere)" } else { $state = "OFF" }
$svcCorr = ""
if ($svcAi) {
    $svcCorr = "$($svcAi.properties.httpCorrelationProtocol)"
    if (-not $svcCorr) { $svcCorr = "not set" }
}
Write-Host "  logging of the models API to Application Insights:  $state"
if ($on) {
    if ($metricsOn) { $mState = "on" } else { $mState = "OFF (the token metric cannot be emitted)" }
    Write-Host "  custom metrics on that setting:  $mState"
    if ($bodiesLogged) { Write-Host "  message bodies are logged - visitors' questions reach the log; -Apply turns that off for the models API" -ForegroundColor Yellow }
    $corrIn = "$($eff.properties.httpCorrelationProtocol)"
    if ($corrIn -eq "W3C") {
        Write-Host "  trace headers on that setting:  W3C - the gateway continues the caller's trace" -ForegroundColor Green
    } else {
        if (-not $corrIn) { $corrIn = "not set" }
        Write-Host "  trace headers on that setting:  $corrIn - the gateway starts a trace of its own; -Apply sets W3C" -ForegroundColor Yellow
    }
}
if ($svcAi -and $svcCorr -ne "W3C") {
    Write-Host "  trace headers on All APIs:  $svcCorr - if eval\gateway_trace_probe.py says the gateway starts a trace of its own, -Apply sets W3C there too" -ForegroundColor Yellow
}

# 6. what reached the log in the last 24 hours
Write-Host "== 3. What reached the log (last 24 hours) =="
$wsId = az monitor log-analytics workspace show -g $rg -n $workspace --query customerId -o tsv
$calls = -1
if ($LASTEXITCODE -eq 0 -and $wsId) {
    $wsId = "$wsId".Trim()
    $kql = "union isfuzzy=true (AppRequests | where TimeGenerated > ago(24h) and Url contains '$gwHost' | summarize n = count() by what = strcat('gateway calls, role name: ', AppRoleName)), (AppMetrics | where TimeGenerated > ago(24h) and Name == 'Total Tokens' | summarize n = count() by what = 'token metric points')"
    $qBody = @{ query = $kql } | ConvertTo-Json -Compress
    $qFile = Write-Body "gateway-logging-query.json" $qBody
    $laUrl = "https://api.loganalytics.io/v1/workspaces/$wsId/query"
    $qRaw = az rest --method post --url $laUrl --resource "https://api.loganalytics.io" --body "@$qFile" -o json
    if ($LASTEXITCODE -eq 0) {
        $res = ($qRaw -join "`n") | ConvertFrom-Json
        $rows = @($res.tables[0].rows)
        $calls = 0
        if ($rows.Count -eq 0) { Write-Host "  nothing from the gateway" -ForegroundColor Yellow }
        foreach ($r in $rows) {
            Write-Host ("  {0,8}  {1}" -f $r[1], $r[0])
            if ("$($r[0])".StartsWith("gateway calls")) { $calls += [int]$r[1] }
        }
    } else {
        Write-Host "  could not query the log workspace (read the error above) - the settings above still stand" -ForegroundColor Yellow
    }
} else {
    Write-Host "  could not find the log workspace $workspace" -ForegroundColor Yellow
}

# 7. the changes
if ($Apply) {
    Write-Host "== 4. Applying =="
    if (-not $logger) {
        Write-Host "  no Application Insights logger - creating one that signs in with the gateway's managed identity"
        $found = az role definition list --name $role --query "[].roleName" -o tsv
        if ($LASTEXITCODE -ne 0) { Stop-Here "could not read the role definitions" }
        if ("$found".Trim() -ne $role) { Stop-Here "the role '$role' is not known in this tenant - nothing was changed" }
        $gwPrincipal = "$($gw.principal)".Trim()
        if (-not $gwPrincipal) { Stop-Here "the gateway has no system-assigned identity - nothing was changed" }
        $q = "[?principalId=='$gwPrincipal' && roleDefinitionName=='$role'].id"
        $has = @(az role assignment list --scope $aiId --query $q -o tsv)
        if ($LASTEXITCODE -ne 0) { Stop-Here "could not list the role assignments on $appi" }
        $has = @($has | Where-Object { "$_".Trim() -ne "" })
        if ($has.Count -eq 0) {
            az role assignment create --assignee-object-id $gwPrincipal --assignee-principal-type ServicePrincipal --role $role --scope $aiId -o none
            if ($LASTEXITCODE -ne 0) { Stop-Here "the role assignment failed - nothing else was changed" }
            Write-Host "  role '$role' granted to the gateway on $appi" -ForegroundColor Green
        }
        $conn = az resource show -g $rg -n $appi --resource-type "Microsoft.Insights/components" --query "properties.ConnectionString" -o tsv
        if ($LASTEXITCODE -ne 0 -or -not $conn) { Stop-Here "could not read the connection string of $appi" }
        $conn = "$conn".Trim()
        $lBody = '{"properties":{"loggerType":"applicationInsights","description":"Application Insights - managed identity (gateway-logging.ps1)","resourceId":"AI_ID","credentials":{"connectionString":"CONN","identityClientId":"SystemAssigned"}}}'
        $lBody = $lBody.Replace("AI_ID", $aiId).Replace("CONN", $conn)
        $lFile = Write-Body "gateway-logging-logger.json" $lBody
        $lRaw = az rest --method put --url "$svc/loggers/${appi}?$v" --body "@$lFile" -o json
        $lExit = $LASTEXITCODE
        Remove-Item $lFile
        if ($lExit -ne 0) { Stop-Here "the gateway refused the new logger - read the error above" }
        $logger = ($lRaw -join "`n") | ConvertFrom-Json
        Write-Host "  logger created: $($logger.name)" -ForegroundColor Green
    }
    $loggerId = "$($logger.id)"
    $dBody = @'
{
  "properties": {
    "loggerId": "LOGGER_ID",
    "alwaysLog": "allErrors",
    "sampling": { "samplingType": "fixed", "percentage": 100 },
    "httpCorrelationProtocol": "W3C",
    "verbosity": "information",
    "logClientIp": false,
    "metrics": true,
    "frontend": {
      "request": { "headers": [], "body": { "bytes": 0 } },
      "response": { "headers": [], "body": { "bytes": 0 } }
    },
    "backend": {
      "request": { "headers": [], "body": { "bytes": 0 } },
      "response": { "headers": [], "body": { "bytes": 0 } }
    }
  }
}
'@
    $dBody = $dBody.Replace("LOGGER_ID", $loggerId)
    $dFile = Write-Body "gateway-logging-diagnostic.json" $dBody
    $dUrl = "$svc/apis/$apiName/diagnostics/$diagName" + "?" + $v
    if ($apiAi) {
        az rest --method put --url $dUrl --headers "If-Match=*" --body "@$dFile" -o none
    } else {
        az rest --method put --url $dUrl --body "@$dFile" -o none
    }
    if ($LASTEXITCODE -ne 0) { Stop-Here "the gateway refused the diagnostic - nothing else was changed; read the error above" }
    $check = Get-Json "$svc/apis/$apiName/diagnostics?$v"
    $mine = @($check.value | Where-Object { $_.name -eq $diagName })
    if ($mine.Count -eq 0) { Stop-Here "the read-back does not show the diagnostic - open the API's Settings in the portal" }
    $null = Show-Diag $mine[0] "now"
    Write-Host "  the models API logs every call to $appi - no headers, no bodies, no client IP" -ForegroundColor Green
    # v1.2: the All APIs diagnostic's trace headers too - only that setting changes, the rest is written back as read
    if ($svcAi -and $svcCorr -ne "W3C") {
        $sp = $svcAi.properties
        if ($sp.PSObject.Properties.Name -contains "httpCorrelationProtocol") {
            $sp.httpCorrelationProtocol = "W3C"
        } else {
            $sp | Add-Member -NotePropertyName "httpCorrelationProtocol" -NotePropertyValue "W3C"
        }
        $sBody = @{ properties = $sp } | ConvertTo-Json -Depth 20 -Compress
        $sFile = Write-Body "gateway-logging-all-apis.json" $sBody
        $sUrl = "$svc/diagnostics/$diagName" + "?" + $v
        az rest --method put --url $sUrl --headers "If-Match=*" --body "@$sFile" -o none
        $sExit = $LASTEXITCODE
        Remove-Item $sFile
        if ($sExit -ne 0) { Stop-Here "the gateway refused the All APIs trace headers - the models API's setting above stands; read the error above" }
        $sCheck = Get-Json "$svc/diagnostics?$v"
        $sMine = @($sCheck.value | Where-Object { $_.name -eq $diagName })
        if ($sMine.Count -gt 0) { $null = Show-Diag $sMine[0] "All APIs" }
        Write-Host "  All APIs: trace headers W3C - run eval\gateway_trace_probe.py again in five minutes" -ForegroundColor Green
    } elseif ($svcAi) {
        Write-Host "  All APIs: trace headers already W3C - nothing to change there"
    }
}
if ($Remove) {
    Write-Host "== 4. Removing =="
    if ($apiAi) {
        $dUrl = "$svc/apis/$apiName/diagnostics/$diagName" + "?" + $v
        az rest --method delete --url $dUrl --headers "If-Match=*"
        if ($LASTEXITCODE -ne 0) { Stop-Here "removing the diagnostic failed" }
        Write-Host "  the models API's own diagnostic removed (the logger is kept)" -ForegroundColor Green
    } else {
        Write-Host "  the models API has no diagnostic of its own - nothing to remove"
    }
}

# 8. next
Write-Host "== Next =="
if ($Apply) {
    Write-Host "  ask the visitor page one question, wait five minutes, then run this script again without -Apply:"
    Write-Host "  section 3 should count the call. Then open the operator workbook: Calls per 5 minutes by outcome."
    Write-Host "  If the token line stays at 0 after a few questions: Application Insights $appi -> Usage and"
    Write-Host "  estimated costs -> Custom metrics (Preview) -> With dimensions -> OK (a portal switch, then wait 15 minutes)."
} elseif ($Remove) {
    Write-Host "  done - the All APIs setting (if any) applies to the models API again."
} elseif ($calls -gt 0) {
    Write-Host "  the gateway's calls reach the log - the workbook's gateway charts should show them." -ForegroundColor Green
    Write-Host "  If a chart is still empty, keep this output."
} elseif ($on) {
    Write-Host "  logging is on but nothing arrived in 24 hours - ask the visitor page one question, wait five minutes, run again."
} else {
    Write-Host "  logging is off - run:  .\infra\gateway-logging.ps1 -Apply" -ForegroundColor Yellow
}
