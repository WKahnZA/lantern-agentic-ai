# backup-account.ps1 - v1.0.2 (; v1.0.2: the DNS record checked.
#   in the zone the network resolves through, and a name check from this machine): the Sweden Central backup account for the nightly export, in ONE script.
# It does operations-steps-2026-10-19.md section 3 ("Set up C") in one go: the account (no public access, no keys, TLS 1.2),
# versioning, the container 'events', a private endpoint in snet-pe beside the dev box (France Central) with its DNS record,
# and your own data role. Run it on the dev box, in <repo>\infra. Safe to run again: it only creates what is missing.
#   powershell -ExecutionPolicy Bypass -File backup-account.ps1          checks, changes nothing
#   powershell -ExecutionPolicy Bypass -File backup-account.ps1 -Apply   creates what is missing
param([switch]$Apply)
$ErrorActionPreference = 'Continue'
$sub   = '<subscription-name>'
$rg    = 'rg-museum-demo'
$sa    = 'stmuseumbkpsdc'
$loc   = 'swedencentral'
$vnet  = 'vnet-museum-demo-frc'
$snet  = 'snet-pe'
$peLoc = 'francecentral'
$pe    = "pe-blob-$sa"
$zone  = 'privatelink.blob.core.windows.net'
$role  = 'Storage Blob Data Contributor'

# Named AzRun, never Az: a function called Az would hide the az command itself.
function AzRun([string[]]$a) {
  $o = & az @a --only-show-errors 2>&1 | ForEach-Object { "$_" }
  return [pscustomobject]@{ ok = ($LASTEXITCODE -eq 0); out = (($o -join ' ').Trim()) }
}
function StopWith([string]$what, $r) {
  $m = $r.out; if ($m.Length -gt 500) { $m = $m.Substring(0, 500) }
  Write-Host "FAILED: $what"
  Write-Host "  $m"
  Write-Host "Nothing after this step was done. Keep these lines."
  exit 1
}

Write-Host "== backup-account.ps1 v1.0.2 - $sa in $loc =="
if ($Apply) { Write-Host "  APPLY: creates what is missing" } else { Write-Host "  CHECK ONLY: nothing will be changed" }
$r = AzRun @('account', 'show', '--query', 'name', '-o', 'tsv')
if (-not $r.ok) { StopWith 'az is not signed in (run az login)' $r }
if ($r.out -ne $sub) { Write-Host "WRONG SUBSCRIPTION: '$($r.out)'. Run: az account set -s $sub"; exit 1 }
Write-Host "  subscription $sub; resource group $rg"
$missing = 0

# 1. The account
$r = AzRun @('storage', 'account', 'show', '-n', $sa, '-g', $rg, '--query', 'primaryLocation', '-o', 'tsv')
if ($r.ok) { Write-Host "  OK       account $sa ($($r.out))" }
elseif (-not $Apply) {
  Write-Host "  MISSING  account $sa - would create it in $loc (no public access, no keys, TLS 1.2)"
  Write-Host "  MISSING  versioning, container 'events', private endpoint $pe in $snet ($peLoc) with its DNS record, your role"
  Write-Host "CHECK: 6 of 6 missing. Run again with -Apply."
  exit 0
}
else {
  $missing++
  $r = AzRun @('storage', 'account', 'create', '-n', $sa, '-g', $rg, '-l', $loc, '--sku', 'Standard_LRS', '--kind', 'StorageV2',
    '--public-network-access', 'Disabled', '--allow-shared-key-access', 'false', '--allow-blob-public-access', 'false',
    '--min-tls-version', 'TLS1_2', '--query', 'provisioningState', '-o', 'tsv')
  if (-not $r.ok) { StopWith "create the account $sa" $r }
  Write-Host "  CREATED  account $sa ($loc, $($r.out))"
}
$said = (AzRun @('storage', 'account', 'show', '-n', $sa, '-g', $rg, '--query', 'id', '-o', 'tsv')).out

# 2. Versioning, so an overwritten night stays recoverable
$r = AzRun @('storage', 'account', 'blob-service-properties', 'show', '-n', $sa, '-g', $rg, '--query', 'isVersioningEnabled', '-o', 'tsv')
if ($r.ok -and $r.out -eq 'true') { Write-Host "  OK       versioning on" }
else {
  $missing++
  if (-not $Apply) { Write-Host "  MISSING  versioning - would switch it on" }
  else {
    $r = AzRun @('storage', 'account', 'blob-service-properties', 'update', '-n', $sa, '-g', $rg, '--enable-versioning', 'true', '--query', 'isVersioningEnabled', '-o', 'tsv')
    if (-not $r.ok) { StopWith 'switch versioning on' $r }
    Write-Host "  CREATED  versioning on"
  }
}

# 3. The container 'events' (through Azure Resource Manager: no data role needed)
$r = AzRun @('storage', 'container-rm', 'exists', '-n', 'events', '--storage-account', $sa, '-g', $rg, '--query', 'exists', '-o', 'tsv')
if ($r.ok -and $r.out -eq 'true') { Write-Host "  OK       container events" }
else {
  $missing++
  if (-not $Apply) { Write-Host "  MISSING  container events - would create it" }
  else {
    $r = AzRun @('storage', 'container-rm', 'create', '-n', 'events', '--storage-account', $sa, '-g', $rg, '--query', 'name', '-o', 'tsv')
    if (-not $r.ok) { StopWith 'create the container events' $r }
    Write-Host "  CREATED  container events"
  }
}

# 4. The private endpoint in snet-pe, beside the dev box (France Central; the account is in Sweden Central)
$q = 'privateLinkServiceConnections[0].privateLinkServiceConnectionState.status'
$r = AzRun @('network', 'private-endpoint', 'show', '-n', $pe, '-g', $rg, '--query', $q, '-o', 'tsv')
if ($r.ok) { Write-Host "  OK       private endpoint $pe ($($r.out))" }
else {
  $missing++
  if (-not $Apply) { Write-Host "  MISSING  private endpoint $pe - would create it in $vnet/$snet ($peLoc)" }
  else {
    Write-Host "  creating the private endpoint (1-2 minutes) ..."
    $r = AzRun @('network', 'private-endpoint', 'create', '-n', $pe, '-g', $rg, '--vnet-name', $vnet, '--subnet', $snet,
      '--private-connection-resource-id', $said, '--group-id', 'blob', '-l', $peLoc, '--connection-name', "$pe-conn",
      '--query', $q, '-o', 'tsv')
    if (-not $r.ok) { StopWith "create the private endpoint $pe" $r }
    Write-Host "  CREATED  private endpoint $pe ($($r.out))"
  }
}

# 5. Its DNS record, in the blob zone this network actually resolves through (v1.0.2: v1.0.1 only checked that a
#    zone group existed; on 19 Oct the dev box could not resolve the account's name, so the record was not in that zone)
$zq = 'privateDnsZoneConfigs[0].privateDnsZoneId'
$zones = AzRun @('network', 'private-dns', 'zone', 'list', '--query', "[?name=='$zone'].id", '-o', 'tsv')
$zid = ''
foreach ($id in ($zones.out -split '\s+' | Where-Object { $_ })) {
  $p = $id -split '/'
  $links = AzRun @('network', 'private-dns', 'link', 'vnet', 'list', '-g', $p[4], '-z', $p[-1], '--query', '[].virtualNetwork.id', '-o', 'tsv')
  if ($links.ok -and $links.out -match "/virtualNetworks/$vnet(\s|$)") { $zid = $id; break }
}
if (-not $zid) { StopWith "find the $zone zone linked to $vnet (in this subscription)" $zones }
$zp = $zid -split '/'; $zrg = $zp[4]; $zname = $zp[-1]
$cur = AzRun @('network', 'private-endpoint', 'dns-zone-group', 'show', '-g', $rg, '--endpoint-name', $pe, '-n', 'default', '--query', $zq, '-o', 'tsv')
$rec = AzRun @('network', 'private-dns', 'record-set', 'a', 'show', '-g', $zrg, '-z', $zname, '-n', $sa, '--query', 'aRecords[0].ipv4Address', '-o', 'tsv')
if ($cur.ok -and $cur.out -eq $zid -and $rec.ok -and $rec.out) { Write-Host "  OK       DNS record $sa -> $($rec.out) in the zone linked to $vnet ($zrg)" }
else {
  $missing++
  if ($cur.ok -and $cur.out -and $cur.out -ne $zid) { Write-Host "  WRONG    the endpoint's record sits in another zone: $($cur.out)" }
  if (-not $Apply) { Write-Host "  MISSING  DNS record $sa in the zone linked to $vnet ($zrg) - would point the endpoint at it" }
  else {
    $r = AzRun @('network', 'private-endpoint', 'dns-zone-group', 'create', '-g', $rg, '--endpoint-name', $pe, '-n', 'default',
      '--private-dns-zone', $zid, '--zone-name', 'blob', '--query', 'name', '-o', 'tsv')
    if (-not $r.ok -and $cur.ok) {
      $d = AzRun @('network', 'private-endpoint', 'dns-zone-group', 'delete', '-g', $rg, '--endpoint-name', $pe, '-n', 'default')
      if (-not $d.ok) { StopWith 'replace the endpoint''s zone group' $d }
      $r = AzRun @('network', 'private-endpoint', 'dns-zone-group', 'create', '-g', $rg, '--endpoint-name', $pe, '-n', 'default',
        '--private-dns-zone', $zid, '--zone-name', 'blob', '--query', 'name', '-o', 'tsv')
    }
    if (-not $r.ok) { StopWith 'point the endpoint at the zone' $r }
    $got = ''
    for ($k = 0; $k -lt 12 -and -not $got; $k++) {
      Start-Sleep -Seconds 5
      $got = (AzRun @('network', 'private-dns', 'record-set', 'a', 'show', '-g', $zrg, '-z', $zname, '-n', $sa, '--query', 'aRecords[0].ipv4Address', '-o', 'tsv')).out
    }
    if (-not $got) { Write-Host "FAILED: no record for $sa appeared in $zname ($zrg) within a minute. Keep these lines."; exit 1 }
    Write-Host "  CREATED  DNS record $sa -> $got in the zone linked to $vnet ($zrg)"
  }
}

# 6. Your own data role on the account (the nightly export runs as you)
$me = (AzRun @('ad', 'signed-in-user', 'show', '--query', 'id', '-o', 'tsv')).out
if (-not $me) { StopWith 'read your own user id (az ad signed-in-user show)' (AzRun @('ad', 'signed-in-user', 'show')) }
$r = AzRun @('role', 'assignment', 'list', '--assignee', $me, '--scope', $said, '--role', $role, '--query', '[].id', '-o', 'tsv')
if ($r.ok -and $r.out) { Write-Host "  OK       your role: $role" }
else {
  $missing++
  if (-not $Apply) { Write-Host "  MISSING  your role: $role - would assign it" }
  else {
    $r = AzRun @('role', 'assignment', 'create', '--assignee-object-id', $me, '--assignee-principal-type', 'User', '--role', $role,
      '--scope', $said, '--query', 'id', '-o', 'tsv')
    if (-not $r.ok) { StopWith "assign $role" $r }
    Write-Host "  CREATED  your role: $role (it can take 5-10 minutes to apply)"
  }
}

# 7. Does this machine resolve the account privately? The export copies through this name (information only).
try { Clear-DnsClientCache -ErrorAction Stop } catch { }
$fqdn = "$sa.blob.core.windows.net"
try { $addr = @([System.Net.Dns]::GetHostAddresses($fqdn) | ForEach-Object { $_.IPAddressToString }) } catch { $addr = @() }
if ($addr.Count -gt 0 -and $addr[0] -like '10.*') { Write-Host "  OK       $fqdn resolves to $($addr[0]) (private)" }
elseif ($addr.Count -gt 0) { Write-Host "  WRONG    $fqdn resolves to $($addr[0]), a public address" }
else { Write-Host "  NOT YET  $fqdn does not resolve here yet (Windows can remember a failed lookup for up to 15 minutes)" }

if (-not $Apply) {
  if ($missing -eq 0) { Write-Host "READY: all 6 in place. Next: nightly_export.ps1 -DryRun on the dev box." }
  else { Write-Host "CHECK: $missing of 6 missing. Run again with -Apply." }
} else {
  Write-Host "DONE: $sa in $loc - no public access, no keys, versioning, container events, private endpoint $pe with its DNS record, your role."
  Write-Host "Next: wait 5-10 minutes, then on the dev box: nightly_export.ps1 -DryRun"
}
