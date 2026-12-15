# alerts.ps1 - v1.3 - the three alerts of the runbook, on the logs that already exist.
#   The guide is failing      the visitor app logs "echo failed" 3+ times in 15 min, or 5+ answers and every one refused
#   The assistants stopped    the agent host's pending count stays above 0 for 15 min, or the host wrote nothing for 15 min
#   A publication failed      the publishing sequence's scan failed, or a compensation ran (public copy removed after a failed event)
#   v1.3: matches PublishCompensated, not PublicCopyRemoved - a planned withdrawal removes a copy too, and must not page anyone
#   (ADR-004 / ADR-010, 12 Oct). Needs publishing v0.1.10 or later live (it logs PublishCompensated); re-run -Create after it.
# Dev box or laptop (az login done), repo root:
#   .\infra\alerts.ps1 -Probe                       read-only: runs each query against the workspace now and prints what it finds
# .\infra\alerts.ps1 -Create creates the action group and the three alert rules (idempotent: re-running updates)
# .\infra\alerts.ps1 -Create -Email you@x.com another mailbox for the action group (default: the signed-in user's)
# .\infra\alerts.ps1 -Remove deletes the three rules and the action group
# Nothing here changes an app. The rules read Log Analytics (log-museum-demo-frc); a rule fires when its query returns a row and
# resolves itself when the query goes quiet (auto-mitigation; Azure does not allow a mute duration together with it).
# v1.1: the queries never travel on a command line. Windows PowerShell 5.1 hands arguments to az.cmd through cmd.exe, which
# breaks on newlines and strips double quotes - the first probe failed with "BadArgumentError: invalid properties" (7 Oct 12:35).
# The probe now calls the Log Analytics query API with a JSON body (Invoke-RestMethod); the rules are created with az rest and a
# JSON body FILE (the same path saga-check / publish-status use). No az extension needed.
param(
    [switch]$Probe,
    [switch]$Create,
    [switch]$Remove,
    [string]$Email = ""
)
$ErrorActionPreference = "Stop"
$rg  = "rg-museum-demo"
$law = "log-museum-demo-frc"
$ag  = "ag-museum-oncall"
$loc = "francecentral"
$api = "2023-03-15-preview"

if (-not ($Probe -or $Create -or $Remove)) { Write-Host "Give -Probe, -Create or -Remove (see the header)."; exit 1 }

# ---------------------------------------------------------------- the three queries (one row returned = the alert fires)
# Single quotes only inside the KQL (the JSON body carries them untouched); @'...' is KQL's verbatim string for the regex.
$qGuide = @"
ContainerAppConsoleLogs_CL
| where TimeGenerated > ago(15m) and ContainerAppName_s == 'ca-visitor-museum-demo-frc'
| summarize failed = countif(Log_s has 'echo failed'), served = countif(Log_s has 'AnswerServed'), refused = countif(Log_s has 'AnswerRefused')
| where failed >= 3 or (served == 0 and refused >= 5)
"@

$qHost = @"
ContainerAppConsoleLogs_CL
| where TimeGenerated > ago(20m) and ContainerAppName_s == 'ca-agents-museum-demo-frc'
| where Log_s has 'pending='
| extend n = toint(extract(@'pending=(\d+)', 1, Log_s))
| summarize total = count(), zeros = countif(n == 0), stuck = countif(n > 0)
| where total == 0 or (zeros == 0 and stuck >= 3)
"@

$qSaga = @"
union isfuzzy=true AppTraces, AppExceptions
| where TimeGenerated > ago(15m)
| extend m = tostring(column_ifexists('Message', '')), om = tostring(column_ifexists('OuterMessage', '')), pid = tostring(column_ifexists('ProblemId', ''))
| where (m has 'func-saga' and (m has 'PublishScanFailed' or m has 'PublishCompensated')) or om has 'publish' or pid has 'publish'
| summarize n = count()
| where n > 0
"@

$rules = @(
    @{ name = "alert-guide-failing";     sev = 1; q = $qGuide
       desc = "The visitor guide is failing: 'echo failed' 3+ times in 15 min, or every answer refused (5+). Runbook: read the visitor app log." },
    @{ name = "alert-assistants-stopped"; sev = 2; q = $qHost
       desc = "The assistants have stopped: the host's pending count above 0 for 20 min, or no host line for 20 min. Runbook: the assistants are not answering." },
    @{ name = "alert-publication-failed"; sev = 2; q = $qSaga
       desc = "A publication failed: the sequence's scan failed or a compensation ran. Runbook: the publishing sequence does nothing." }
)

# ---------------------------------------------------------------- the workspace
$lawId = az monitor log-analytics workspace show -n $law -g $rg --query id -o tsv
$cust  = az monitor log-analytics workspace show -n $law -g $rg --query customerId -o tsv
if ([string]::IsNullOrWhiteSpace($lawId)) { Write-Host "workspace $law not found in $rg" -ForegroundColor Red; exit 1 }
$rgPath = $lawId -replace '/providers/.*$', ''        # /subscriptions/<id>/resourceGroups/rg-museum-demo

function Write-Json($path, $obj) {
    $json = $obj | ConvertTo-Json -Depth 12
    [IO.File]::WriteAllText($path, $json, (New-Object System.Text.UTF8Encoding $false))   # no BOM: az rest reads it as plain JSON
}

function Query-Law($kql) {
    $token = az account get-access-token --resource https://api.loganalytics.io --query accessToken -o tsv
    $body  = @{ query = $kql; timespan = "PT2H" } | ConvertTo-Json -Depth 3
    $uri   = "https://api.loganalytics.io/v1/workspaces/$cust/query"
    return Invoke-RestMethod -Method Post -Uri $uri -Headers @{ Authorization = "Bearer $token" } -ContentType "application/json" -Body $body
}

function Show-Rows($t) {
    $names = @($t.columns | ForEach-Object { $_.name })
    foreach ($row in $t.rows) {
        $parts = @(); for ($i = 0; $i -lt $names.Count; $i++) { $parts += "$($names[$i])=$($row[$i])" }
        Write-Host ("  " + ($parts -join "  "))
    }
}

if ($Probe) {
    Write-Host "== Probe: each query against $law now (a row = the alert would fire) =="
    foreach ($r in $rules) {
        Write-Host "`n-- $($r.name)"
        try {
            $t = (Query-Law $r.q).tables[0]
            if (-not $t.rows -or $t.rows.Count -eq 0) { Write-Host "  no row - quiet (good)" -ForegroundColor Green }
            else { Write-Host "  WOULD FIRE:" -ForegroundColor Red; Show-Rows $t }
        } catch { Write-Host "  query failed: $($_.Exception.Message)" -ForegroundColor Yellow }
    }
    Write-Host "`nThe tables the rules read - rows in the last 2 hours and the newest line (empty = the logs are not landing here):"
    $tables = @"
union isfuzzy=true ContainerAppConsoleLogs_CL, AppTraces, AppExceptions
| where TimeGenerated > ago(2h)
| summarize rows = count(), newest = max(TimeGenerated) by Type
"@
    try {
        $t = (Query-Law $tables).tables[0]
        if (-not $t.rows -or $t.rows.Count -eq 0) { Write-Host "  no rows in any of the three tables in the last 2 hours" -ForegroundColor Yellow }
        else { Show-Rows $t }
    } catch { Write-Host "  query failed: $($_.Exception.Message)" -ForegroundColor Yellow }
    Write-Host "`nKeep everything above."
    exit 0
}

if ($Remove) {
    foreach ($r in $rules) {
        $url = "https://management.azure.com$rgPath/providers/Microsoft.Insights/scheduledQueryRules/$($r.name)?api-version=$api"
        az rest --method delete --url $url --output none 2>$null
        Write-Host "  removed $($r.name)"
    }
    az monitor action-group delete -g $rg -n $ag --output none 2>$null
    Write-Host "  removed $ag"
    exit 0
}

# ---------------------------------------------------------------- create / update
if ([string]::IsNullOrWhiteSpace($Email)) { $Email = az ad signed-in-user show --query mail -o tsv }
if ([string]::IsNullOrWhiteSpace($Email)) { Write-Host "no e-mail found for the signed-in user - give -Email" -ForegroundColor Red; exit 1 }

Write-Host "== 1. Action group $ag -> $Email =="
az monitor action-group create -g $rg -n $ag --short-name museum --action email oncall $Email --output none
$agId = az monitor action-group show -g $rg -n $ag --query id -o tsv
Write-Host "  ok"

Write-Host "== 2. The three rules (az rest, JSON body file) =="
foreach ($r in $rules) {
    $body = @{
        location   = $loc
        properties = @{
            displayName         = $r.name
            description         = $r.desc
            severity            = $r.sev
            enabled             = $true
            evaluationFrequency = "PT5M"
            windowSize          = "PT15M"
            scopes              = @($lawId)
            autoMitigate        = $true            # the alert resolves itself when the query goes quiet (Azure refuses this together with a mute duration, 7 Oct 12:51 - so no mute: a 15-min window at a 5-min cadence re-fires at most every evaluation while the fault lasts)
            criteria            = @{ allOf = @(@{
                query           = $r.q
                timeAggregation = "Count"
                operator        = "GreaterThan"
                threshold       = 0
                failingPeriods  = @{ numberOfEvaluationPeriods = 1; minFailingPeriodsToAlert = 1 }
            }) }
            actions             = @{ actionGroups = @($agId) }
        }
    }
    $tmp = Join-Path $env:TEMP "$($r.name).json"
    Write-Json $tmp $body
    $url = "https://management.azure.com$rgPath/providers/Microsoft.Insights/scheduledQueryRules/$($r.name)?api-version=$api"
    az rest --method put --url $url --body "@$tmp" --output none
    if ($LASTEXITCODE -eq 0) { Write-Host "  created/updated $($r.name) (severity $($r.sev))" } else { Write-Host "  FAILED $($r.name)" -ForegroundColor Red }
    Remove-Item $tmp -ErrorAction SilentlyContinue
}

Write-Host "`n== 3. What exists now =="
$list = "https://management.azure.com$rgPath/providers/Microsoft.Insights/scheduledQueryRules?api-version=$api"
az rest --method get --url $list --query "value[].{name:name, enabled:properties.enabled, severity:properties.severity}" -o table
Write-Host "`nTest it: stop the agent host for 25 minutes (az containerapp update -n ca-agents-museum-demo-frc -g rg-museum-demo --min-replicas 0 --max-replicas 0),"
Write-Host "wait for the mail 'alert-assistants-stopped', then restore (--min-replicas 1 --max-replicas 1). Note the minutes in docs/environment.md."
Write-Host "Keep everything above."
