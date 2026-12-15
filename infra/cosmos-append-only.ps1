<#
cosmos-append-only.ps1 - v1 (8 October 2026, night). Z2 of design-notes/zero-trust-alignment.md: the ledger becomes append-only
AS A PERMISSION for the two assistant identities. Today id-agents (the host) and id-saga (the publishing sequence) hold the
Cosmos "Built-in Data Contributor" role, which can replace and delete documents - although their code never does (every writer
uses create_item; test_host pins it). After this script the two identities hold a custom data-plane role that can CREATE and
READ events and nothing else: a stolen host token could add an event, never alter or remove one.

Run on the LAPTOP in PowerShell (management plane; az login done; subscription set by the script):
  powershell -ExecutionPolicy Bypass -File .\infra\cosmos-append-only.ps1 -Status     what the two identities hold now
  powershell -ExecutionPolicy Bypass -File .\infra\cosmos-append-only.ps1 -Apply      role definition + the two assignments,
                                                                                      then the Contributor assignments REMOVED
  powershell -ExecutionPolicy Bypass -File .\infra\cosmos-append-only.ps1 -Rollback   re-grant Contributor to both (one minute)
After -Apply: ask for the assistants on one object in the Workbench; the proposal must arrive as before (the host reads and
creates). If the host prints a 403 ("Forbidden") in its log instead, run -Rollback and paste the line - the role lacks an action.
Roles take up to five minutes to apply. Nothing here touches the Workbench's identity or Alex's own data-plane role.
#>
param([switch]$Status, [switch]$Apply, [switch]$Rollback)
$ErrorActionPreference = "Stop"
$sub = "00000000-0000-0000-0000-000000000000"
$rg  = "rg-museum-demo"
$acct = "cosmos-museum-demo-frc"
az account set --subscription $sub | Out-Null

$agents = "00000000-0000-0000-0000-000000000012"   # id-agents-museum-demo-frc
$saga   = "00000000-0000-0000-0000-000000000013"   # id-saga-museum-demo-frc
$contrib = "00000000-0000-0000-0000-000000000002"   # Built-in Data Contributor
$roleId  = "7a1d3c2e-5b64-4f0e-9c8a-2d6f1e0b9a41"   # MNAR Ledger Append-Only (infra\cosmos-append-only-role.json)
$body    = "infra\cosmos-append-only-role.json"
if (-not (Test-Path $body)) { $body = "cosmos-append-only-role.json" }   # when run from inside infra\

function Assignments {
  $json = az cosmosdb sql role assignment list -g $rg -a $acct -o json 2>&1 | Out-String
  if ($json -match "ERROR") { throw "role assignment list failed: $json" }
  return @($json | ConvertFrom-Json)
}
function RoleOf($row) {
  $id = ($row.roleDefinitionId -split "/")[-1]
  if ($id -eq $contrib) { return "Built-in Data Contributor" }
  if ($id -eq $roleId)  { return "MNAR Ledger Append-Only" }
  return $id
}
function Show {
  $rows = Assignments
  foreach ($pair in @(@("id-agents", $agents), @("id-saga", $saga))) {
    $mine = @($rows | Where-Object { $_.principalId -eq $pair[1] })
    $names = ($mine | ForEach-Object { RoleOf $_ }) -join ", "
    if (-not $names) { $names = "(no Cosmos data-plane role)" }
    Write-Host ("{0,-10} -> {1}: {2}" -f $pair[0], $acct, $names)
  }
}

if ($Status -or (-not $Apply -and -not $Rollback)) { Show; exit 0 }

if ($Rollback) {
  foreach ($pair in @(@("id-agents", $agents), @("id-saga", $saga))) {
    $have = @((Assignments) | Where-Object { $_.principalId -eq $pair[1] -and (RoleOf $_) -eq "Built-in Data Contributor" }).Count
    if ($have -gt 0) { Write-Host "$($pair[0]): Contributor already present"; continue }
    az cosmosdb sql role assignment create -g $rg -a $acct --role-definition-id $contrib --principal-id $pair[1] --scope "/" -o none
    Write-Host "$($pair[0]): Contributor re-granted"
  }
  Show; exit 0
}

# -Apply
Write-Host "== 1. the role definition (create once; exists -> kept) =="
$exists = az cosmosdb sql role definition exists -g $rg -a $acct --id $roleId -o tsv
if ($exists -eq "true") { Write-Host "MNAR Ledger Append-Only: already defined" }
else {
  az cosmosdb sql role definition create -g $rg -a $acct --body "@$body" -o none
  Write-Host "MNAR Ledger Append-Only: defined (create + read + query + change feed + metadata; no replace, upsert or delete)"
}
Write-Host "== 2. assign it to the two assistant identities =="
foreach ($pair in @(@("id-agents", $agents), @("id-saga", $saga))) {
  $have = @((Assignments) | Where-Object { $_.principalId -eq $pair[1] -and (RoleOf $_) -eq "MNAR Ledger Append-Only" }).Count
  if ($have -gt 0) { Write-Host "$($pair[0]): already assigned"; continue }
  az cosmosdb sql role assignment create -g $rg -a $acct --role-definition-id $roleId --principal-id $pair[1] --scope "/" -o none
  Write-Host "$($pair[0]): assigned"
}
Write-Host "== 3. remove Built-in Data Contributor from the two (the tightening) =="
foreach ($pair in @(@("id-agents", $agents), @("id-saga", $saga))) {
  $old = @((Assignments) | Where-Object { $_.principalId -eq $pair[1] -and (RoleOf $_) -eq "Built-in Data Contributor" })
  if ($old.Count -eq 0) { Write-Host "$($pair[0]): no Contributor assignment to remove"; continue }
  foreach ($a in $old) {
    $aid = ($a.id -split "/")[-1]
    az cosmosdb sql role assignment delete -g $rg -a $acct --role-assignment-id $aid --yes -o none
    Write-Host "$($pair[0]): Contributor removed ($aid)"
  }
}
Show
Write-Host "next: ask for the assistants on one object in the Workbench; the proposal must arrive. A 403 in the host log -> -Rollback."
Write-Host "record: docs/environment.md section 4.1 and the decisions log (Z2 applied)."
