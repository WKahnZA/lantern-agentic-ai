# content-check.ps1 - unit 24 (16 Oct 2026; tracker E-20). Switches the content check at intake on for the Workbench (v5.38): the
# Workbench gets the same Content Safety endpoint the guide already uses (read from the visitor app - nothing typed), and the script
# confirms the Workbench's identity (id-agents) holds Cognitive Services User on the resource (role-assignments.ps1 grants it).
# Run AFTER deploy-workbench.ps1 has put v5.38 live (an older Workbench ignores the setting).
# Dev box or laptop (az login), in <repo>\infra:
#   powershell -ExecutionPolicy Bypass -File content-check.ps1            read-only: the endpoint, the role, the Workbench's version and setting
#   powershell -ExecutionPolicy Bypass -File content-check.ps1 -Apply     sets CONTENT_SAFETY_ENDPOINT on the Workbench (a new revision)
#   powershell -ExecutionPolicy Bypass -File content-check.ps1 -Off       removes it (the check reads 'off' again)
param([switch]$Apply, [switch]$Off)
$ErrorActionPreference = "Stop"
$rg = "rg-museum-demo"; $wb = "ca-workbench-museum-demo-frc"; $vis = "ca-visitor-museum-demo-frc"; $cs = "cs-museum-demo-frc"
$q = "properties.template.containers[0].env[?name=='CONTENT_SAFETY_ENDPOINT'].value | [0]"
$ep = az containerapp show -n $vis -g $rg --query $q -o tsv
if ($LASTEXITCODE -ne 0 -or -not $ep) { Write-Host "the guide has no CONTENT_SAFETY_ENDPOINT - run create-echo-resources.ps1 -Apply first" -ForegroundColor Red; exit 1 }
$now = az containerapp show -n $wb -g $rg --query $q -o tsv
$csId = az cognitiveservices account show -n $cs -g $rg --query id -o tsv
$agents = az identity show -n id-agents-museum-demo-frc -g $rg --query principalId -o tsv
$has = az role assignment list --assignee $agents --scope $csId --query "[?roleDefinitionName=='Cognitive Services User'] | length(@)" -o tsv
$fqdn = az containerapp show -n $wb -g $rg --query "properties.configuration.ingress.fqdn" -o tsv
Write-Host ("endpoint (from the guide): {0}" -f $ep)
Write-Host ("Workbench setting now    : {0}" -f $(if ($now) { $now } else { "(not set - the check reads 'off')" }))
Write-Host ("id-agents on {0}: Cognitive Services User x{1}" -f $cs, $has)
if ($has -lt 1) { Write-Host "the role is missing: run role-assignments.ps1 (it grants it), then this again" -ForegroundColor Red; exit 1 }
if (-not ($Apply -or $Off)) { Write-Host "Read-only. -Apply switches the check on." -ForegroundColor Yellow; exit 0 }
if ($Off) { az containerapp update -n $wb -g $rg --remove-env-vars CONTENT_SAFETY_ENDPOINT --output none; Write-Host "removed - the check reads 'off'"; exit 0 }
$ev = "CONTENT_SAFETY_ENDPOINT=" + $ep
az containerapp update -n $wb -g $rg --set-env-vars $ev --output none
if ($LASTEXITCODE -ne 0) { Write-Host "the update failed - nothing changed" -ForegroundColor Red; exit 1 }
$h = Invoke-RestMethod -Uri ("https://" + $fqdn + "/health") -TimeoutSec 30
Write-Host ("ON - the Workbench answers {0}" -f ($h | ConvertTo-Json -Compress)) -ForegroundColor Green
