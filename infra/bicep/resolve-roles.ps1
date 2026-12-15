# resolve-roles.ps1 - unit 23 (16 Oct 2026). READ-ONLY. Looks up every role and policy definition named in roles.json in the signed-in
# subscription and writes roles.resolved.json (the ids main.bicep loads). Stops - and writes nothing - if any name is unknown.
# Why: role ids are never written from memory (9 Oct 2026: "Azure AI User" was renamed "Foundry User" and a script built on the old
# name failed). A role renamed again is caught here, before any template runs.
# Dev box or laptop (az login done, the target subscription selected), in infra\bicep:
#   powershell -ExecutionPolicy Bypass -File resolve-roles.ps1
# OK:          "RESOLVED: 15 roles, 4 policies -> roles.resolved.json"
# Goes wrong:  "NOT FOUND: <name>" - nothing written; check the name with:  az role definition list --name "<name>" --query "[].roleName"
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$spec = Get-Content (Join-Path $here "roles.json") -Raw | ConvertFrom-Json
$out = [ordered]@{ roles = [ordered]@{}; policies = [ordered]@{}; resolvedAt = (Get-Date).ToString("yyyy-MM-dd HH:mm"); subscription = "" }
$out.subscription = (az account show --query id -o tsv)
if ($LASTEXITCODE -ne 0 -or -not $out.subscription) { Write-Host "Not signed in: run az login, then az account set --subscription <id>." -ForegroundColor Red; exit 1 }
$missing = @()
foreach ($p in $spec.roles.PSObject.Properties) {
    $names = @($p.Value.name) + @($p.Value.alt | Where-Object { $_ })
    $id = ""
    foreach ($n in $names) {
        $id = az role definition list --name "$n" --query "[0].name" -o tsv
        if ($LASTEXITCODE -eq 0 -and $id) { if ($n -ne $p.Value.name) { Write-Host "  note: '$($p.Value.name)' found under its earlier name '$n'" }; break }
    }
    if (-not $id) { $missing += "role: $($p.Value.name)" } else { $out.roles[$p.Name] = $id; Write-Host ("  role    {0,-34} {1}" -f $p.Value.name, $id) }
}
foreach ($p in $spec.policies.PSObject.Properties) {
    $q = "[?displayName=='" + $p.Value.displayName + "' && policyType=='BuiltIn'].id | [0]"
    $id = az policy definition list --query $q -o tsv
    if ($LASTEXITCODE -ne 0 -or -not $id) { $missing += "policy: $($p.Value.displayName)" } else { $out.policies[$p.Name] = $id; Write-Host ("  policy  {0,-48} found" -f $p.Value.displayName) }
}
if ($missing.Count -gt 0) {
    foreach ($m in $missing) { Write-Host "NOT FOUND: $m" -ForegroundColor Red }
    Write-Host "Nothing written." -ForegroundColor Red; exit 1
}
$json = $out | ConvertTo-Json -Depth 4
[System.IO.File]::WriteAllText((Join-Path $here "roles.resolved.json"), $json, (New-Object System.Text.UTF8Encoding $false))
Write-Host ("RESOLVED: {0} roles, {1} policies -> roles.resolved.json" -f $out.roles.Count, $out.policies.Count) -ForegroundColor Green
