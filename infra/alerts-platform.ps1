# alerts-platform.ps1 - unit 24 (16 Oct 2026; tracker F-01/F-14 - the demo's platform alerts). Beside alerts.ps1's three log alerts
# (the guide failing, the assistants stopped, a publication failed), on the same action group (ag-museum-oncall), three more:
#   alert-5xx-<app>        the Workbench or the visitor page answered a server error (5xx) - Container Apps' Requests metric, 5 min
#   alert-host-no-replica  the agent host has no running replica - Container Apps' Replicas metric below 1 for 5 min
#   alert-p95-<app>        p95 response time above the target for 15 min - from the request traces (App Insights requests); created
#                          only with -WithTraces, i.e. once the request traces (visitor v0.6.13 / host v0.7.6 + app-telemetry.ps1) are live
# Held until Alex says yes. Dev box or laptop (az login), in <repo>\infra:
#   powershell -ExecutionPolicy Bypass -File alerts-platform.ps1 -Probe                 read-only: the metrics now, and whether traces land
#   powershell -ExecutionPolicy Bypass -File alerts-platform.ps1 -Create                the 5xx and replica alerts (idempotent)
#   powershell -ExecutionPolicy Bypass -File alerts-platform.ps1 -Create -WithTraces    also the p95 alerts
#   powershell -ExecutionPolicy Bypass -File alerts-platform.ps1 -Remove
# Probe's three metric lines read the values as a list and add them (or take the largest) here. They asked
# az for "sum(...)" and "max(...)": on Windows az is a batch file and cmd broke on the ")" of that argument, which PowerShell passes
# unquoted when it holds no space ("-o was unexpected at this time", dev box, 21 Oct 11:34). An empty series counts as 0.
param([switch]$Probe, [switch]$Create, [switch]$Remove, [switch]$WithTraces,
      [int]$P95Visitor = 8, [int]$P95Workbench = 3)       # seconds: the crowd test's target (M16 p95 <= 8 s); the Workbench's own
$ErrorActionPreference = "Stop"
$rg = "rg-museum-demo"; $ag = "ag-museum-oncall"; $law = "log-museum-demo-frc"
$apps = @{ workbench = "ca-workbench-museum-demo-frc"; visitor = "ca-visitor-museum-demo-frc"; agents = "ca-agents-museum-demo-frc" }
if (-not ($Probe -or $Create -or $Remove)) { Write-Host "Give -Probe, -Create or -Remove (see the header)."; exit 1 }
function Get-Numbers($lines) {
    # the numbers in az's tsv lines, one a line, read in the invariant culture; "None" or an empty line is no number
    $found = @()
    foreach ($l in @($lines)) {
        $s = "$l".Trim()
        $d = 0.0
        if ($s -and [double]::TryParse($s, [Globalization.NumberStyles]::Float, [Globalization.CultureInfo]::InvariantCulture, [ref]$d)) { $found += $d }
    }
    return ,$found
}
function Get-Total($lines) { $acc = 0.0; foreach ($x in (Get-Numbers $lines)) { $acc += $x }; return $acc.ToString([Globalization.CultureInfo]::InvariantCulture) }
function Get-Highest($lines) { $top = 0.0; foreach ($x in (Get-Numbers $lines)) { if ($x -gt $top) { $top = $x } }; return $top.ToString([Globalization.CultureInfo]::InvariantCulture) }
$ids = @{}
foreach ($k in $apps.Keys) { $ids[$k] = az containerapp show -g $rg -n $apps[$k] --query id -o tsv; if ($LASTEXITCODE -ne 0 -or -not $ids[$k]) { Write-Host "not found: $($apps[$k])" -ForegroundColor Red; exit 1 } }

if ($Probe) {
    foreach ($k in @("workbench", "visitor")) {
        $f = "--filter", "statusCodeCategory eq '5xx'"
        $vals = @(az monitor metrics list --resource $ids[$k] --metric Requests @f --interval PT1H --aggregation Total --offset 24h --query "value[0].timeseries[].data[].total" -o tsv)
        if ($LASTEXITCODE -ne 0) { $shown = "not read (the az error is above)" } else { $shown = Get-Total $vals }
        Write-Host ("  {0,-10} 5xx in the last 24 h: {1}" -f $k, $shown)
    }
    $vals = @(az monitor metrics list --resource $ids.agents --metric Replicas --interval PT5M --aggregation Maximum --offset 1h --query "value[0].timeseries[].data[].maximum" -o tsv)
    if ($LASTEXITCODE -ne 0) { $shown = "not read (the az error is above)" } else { $shown = Get-Highest $vals }
    Write-Host ("  agent host replicas (max, last hour): {0}" -f $shown)
    $cust = az monitor log-analytics workspace show -n $law -g $rg --query customerId -o tsv
    $t = az monitor log-analytics query -w $cust --analytics-query "AppRequests | where TimeGenerated > ago(1d) | summarize n = count() by AppRoleName" -o table | Out-String
    Write-Host "  request traces in the last day (AppRequests by app; none = -WithTraces must wait):"; Write-Host $t
    exit 0
}

$names = @("alert-5xx-workbench", "alert-5xx-visitor", "alert-host-no-replica")
if ($Remove) {
    foreach ($n in $names) { az monitor metrics alert delete -g $rg -n $n --output none; Write-Host "  removed $n" }
    foreach ($n in @("alert-p95-workbench", "alert-p95-visitor")) { az monitor scheduled-query delete -g $rg -n $n --yes --output none; Write-Host "  removed $n (if it existed)" }
    exit 0
}

$agId = az monitor action-group show -g $rg -n $ag --query id -o tsv
if ($LASTEXITCODE -ne 0 -or -not $agId) { Write-Host "the action group $ag does not exist: run alerts.ps1 -Create first" -ForegroundColor Red; exit 1 }
foreach ($k in @("workbench", "visitor")) {
    $c = "--condition", "total Requests > 0 where statusCodeCategory includes 5xx"
    az monitor metrics alert create -g $rg -n "alert-5xx-$k" --scopes $ids[$k] @c --window-size 5m --evaluation-frequency 1m --severity 2 --action $agId --description "The $k app answered a server error (5xx). Runbook: read the app's console log." --output none
    if ($LASTEXITCODE -ne 0) { Write-Host "FAILED: alert-5xx-$k" -ForegroundColor Red; exit 1 }; Write-Host "  alert-5xx-$k" -ForegroundColor Green
}
$c = "--condition", "max Replicas < 1"
az monitor metrics alert create -g $rg -n "alert-host-no-replica" --scopes $ids.agents @c --window-size 5m --evaluation-frequency 1m --severity 1 --action $agId --description "The agent host has no running replica: the assistants are not answering. Runbook: the assistants are not answering." --output none
if ($LASTEXITCODE -ne 0) { Write-Host "FAILED: alert-host-no-replica" -ForegroundColor Red; exit 1 }; Write-Host "  alert-host-no-replica" -ForegroundColor Green

if ($WithTraces) {
    $lawId = az monitor log-analytics workspace show -n $law -g $rg --query id -o tsv
    foreach ($p in @(@("visitor", $P95Visitor), @("workbench", $P95Workbench))) {
        $ms = $p[1] * 1000
        $q = "AppRequests | where AppRoleName has '" + $p[0] + "' | summarize p95 = percentile(DurationMs, 95) | where p95 > " + $ms
        $c = "--condition", "count 'P95' > 0", "--condition-query", ("P95=" + $q)
        az monitor scheduled-query create -g $rg -n ("alert-p95-" + $p[0]) --scopes $lawId @c --window-size 15m --evaluation-frequency 5m --severity 2 --action-groups $agId --description ("p95 response time of the " + $p[0] + " above " + $p[1] + " s for 15 min") --output none
        if ($LASTEXITCODE -ne 0) { Write-Host ("FAILED: alert-p95-" + $p[0] + " (the scheduled-query extension may need: az extension add -n scheduled-query)") -ForegroundColor Red; exit 1 }
        Write-Host ("  alert-p95-" + $p[0]) -ForegroundColor Green
    }
}
Write-Host "DONE - the platform alerts are on $ag." -ForegroundColor Green
