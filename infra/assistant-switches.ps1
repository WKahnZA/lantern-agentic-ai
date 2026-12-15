<#
assistant-switches.ps1 - v1.1 (21 October 2026, unit 52b). One script for the three model steps of units 52 and 53: it shows
each switch on its app, and changes ONE with -Set NAME=on|off (a new revision of that app; every other setting stays as it is).

  TRACE_MODEL     agent host   Trace reads the provenance texts with a model, follows leads, says where to look next (unit 52)
  LOUPE_JUDGE     agent host   Loupe asks the judge about each field of Folio's proposal (unit 53)
  MAQUETTE_MODEL  Workbench    Maquette groups works by meaning for an exhibition (unit 53)

v1.1: three switches - Cachet's part of unit 53 was dropped (Alex, 21 Oct 13:23: Cachet stays the rights engine, rules only).
Every switch is OFF until set: off = the rules alone, exactly as before the model step. On = the model reads and proposes; the
rules still decide; on any model error, refusal or time-out the rules' result is written, with the reason. A switch that its
app's code does not know yet (a unit not deployed) changes nothing until that code is deployed.

Run from <repo>\infra on the dev box, signed in with az:
  powershell -ExecutionPolicy Bypass -File assistant-switches.ps1                        the three switches, read-only
  powershell -ExecutionPolicy Bypass -File assistant-switches.ps1 -Set TRACE_MODEL=on    one switch on
  powershell -ExecutionPolicy Bypass -File assistant-switches.ps1 -Set TRACE_MODEL=off   and off again
Measure before a switch goes on (docs\runbook.md: the switch, what to watch, how to turn it off). Production: the same switches
are parameters of infra\bicep, all off by default.
#>
param([string]$Set = "")
$ErrorActionPreference = "Stop"
$rg = "rg-museum-demo"
$appNames = @{ host = "ca-agents-museum-demo-frc"; workbench = "ca-workbench-museum-demo-frc" }
$switchList = [ordered]@{
    "TRACE_MODEL"    = @{ app = "host";      unit = "52"; what = "Trace reads with a model" }
    "LOUPE_JUDGE"    = @{ app = "host";      unit = "53"; what = "Loupe asks the judge" }
    "MAQUETTE_MODEL" = @{ app = "workbench"; unit = "53"; what = "Maquette groups by meaning" }
}
$onWords = @("1", "true", "yes", "on")

function Fail($msg) { Write-Host $msg -ForegroundColor Red; exit 1 }

function Get-AppEnv($appName) {
    $raw = az containerapp show -n $appName -g $rg --query "properties.template.containers[0].env" -o json
    if ($LASTEXITCODE -ne 0) { Fail "could not read $appName in $rg - az login? az account set?" }
    $text = ($raw | Out-String).Trim()
    if (-not $text -or $text -eq "null") { return $null }
    return (ConvertFrom-Json -InputObject $text)
}

function Get-Value($rows, $settingName) {
    $row = $rows | Where-Object { $_.name -eq $settingName } | Select-Object -First 1
    if ($row) { return [string]$row.value }
    return ""
}

function Show-Switches {
    $seen = @{}
    foreach ($key in $switchList.Keys) {
        $entry = $switchList[$key]
        $appName = $appNames[$entry.app]
        if (-not $seen.ContainsKey($appName)) { $seen[$appName] = Get-AppEnv $appName }
        $val = Get-Value $seen[$appName] $key
        $state = "off (not set)"
        if ($val) { $state = "off" }
        if ($onWords -contains $val.ToLower()) { $state = "ON" }
        $colour = "Gray"
        if ($state -eq "ON") { $colour = "Green" }
        Write-Host ("  {0,-15} {1,-14} {2,-30} {3} (unit {4})" -f $key, $state, $appName, $entry.what, $entry.unit) -ForegroundColor $colour
    }
}

if (-not $Set) {
    Write-Host "== the model steps' switches (off = the rules alone, as before; read-only) =="
    Show-Switches
    Write-Host "Change one: -Set NAME=on or -Set NAME=off (a new revision of that app)."
    exit 0
}

if ($Set -notmatch '^([A-Za-z_]+)=(on|off)$') { Fail "-Set takes NAME=on or NAME=off, for example -Set TRACE_MODEL=on" }
$switchName = $Matches[1].ToUpper()
$wanted = $Matches[2].ToLower()
if (-not $switchList.Contains($switchName)) { Fail ("unknown switch {0} - one of: {1}" -f $switchName, (@($switchList.Keys) -join ", ")) }
$target = $appNames[$switchList[$switchName].app]
$newValue = "0"
if ($wanted -eq "on") { $newValue = "1" }

Write-Host "== $switchName=$wanted on $target (a new revision; every other setting stays) =="
az containerapp update -n $target -g $rg --set-env-vars "$switchName=$newValue" --output none
if ($LASTEXITCODE -ne 0) { Fail "the update failed - paste the error above; nothing else changed" }
Write-Host "  done: the app restarts on the new revision (about a minute)."
Show-Switches
if ($wanted -eq "on") {
    Write-Host "Watch it (docs\runbook.md): each run's line says its runtime; on any model error or time-out the rules' result is written."
    Write-Host ("Turn it off at any time:  -Set {0}=off" -f $switchName)
}
