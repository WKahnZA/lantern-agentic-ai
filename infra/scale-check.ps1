# scale-check.ps1 - unit 24 (16 Oct 2026; tracker E-27). READ-ONLY: the replica and concurrency settings of the three apps and the
# publishing sequence, as live, against what the design says (E-27; scaling-and-load.md; the production values are in infra/bicep).
#   visitor    min 1, max 5, HTTP rule 20 concurrent requests a replica (deploy-visitor.ps1, 8 Oct)
#   workbench  min 1, max 1 (staff; pinned by deploy-workbench.ps1)
# agents min 1, max 1 - ONE replica by design (the host is the single writer of its lease and in-tray)
# Dev box or laptop (az login), any folder:  powershell -ExecutionPolicy Bypass -File scale-check.ps1
# OK: "SCALE AS DESIGNED"; otherwise one line per difference.
$ErrorActionPreference = "Stop"
$rg = "rg-museum-demo"
$want = [ordered]@{
    "ca-visitor-museum-demo-frc"   = @{ min = 1; max = 5; http = 20 }
    "ca-workbench-museum-demo-frc" = @{ min = 1; max = 1; http = $null }
    "ca-agents-museum-demo-frc"    = @{ min = 1; max = 1; http = $null }
}
$diff = 0
foreach ($app in $want.Keys) {
    $s = az containerapp show -g $rg -n $app --query "properties.template.scale" -o json | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0) { Write-Host "cannot read $app" -ForegroundColor Red; exit 1 }
    $http = $null
    foreach ($r in @($s.rules)) { if ($r.http) { $http = [int]$r.http.metadata.concurrentRequests } }
    $w = $want[$app]
    $line = "{0,-30} min {1} max {2} http {3}" -f $app, $s.minReplicas, $s.maxReplicas, $(if ($http) { $http } else { "-" })
    $bad = ($s.minReplicas -ne $w.min) -or ($s.maxReplicas -ne $w.max) -or ($w.http -and $http -ne $w.http)
    if ($bad) { $diff++; Write-Host ("DIFFERS  " + $line + ("   (design: min {0} max {1} http {2})" -f $w.min, $w.max, $(if ($w.http) { $w.http } else { "-" }))) -ForegroundColor Yellow }
    else { Write-Host ("ok       " + $line) -ForegroundColor Green }
}
$f = az functionapp show -g $rg -n func-saga-museum-demo-frc --query "properties.functionAppConfig.scaleAndConcurrency" -o json | ConvertFrom-Json
if ($f) { Write-Host ("ok       {0,-30} max instances {1}, memory {2} MB (Flex Consumption)" -f "func-saga-museum-demo-frc", $f.maximumInstanceCount, $f.instanceMemoryMB) }
if ($diff -eq 0) { Write-Host "SCALE AS DESIGNED" -ForegroundColor Green } else { Write-Host "$diff app(s) differ from the design - paste the DIFFERS lines" -ForegroundColor Yellow }
