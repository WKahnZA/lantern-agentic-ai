# workbench-settings.ps1 - v1 (28 Sept 2026)
# Applies the Workbench container app settings: identity, Key Vault references, environment variables.
# Safe to run again: every step creates or updates; nothing is deleted.
# Run from any machine signed in to tenant <tenant-id> / subscription <subscription-name>
# (the jumpbox after 'az login', or the laptop after 'az login --tenant ...').
# Companion: docs/work-session-guide-3-steps.md section 6.4. Records: docs/environment.md section 3.

$ErrorActionPreference = "Stop"

$app      = "ca-workbench-museum-demo-frc"
$rg       = "rg-museum-demo"
$sub      = "00000000-0000-0000-0000-000000000000"
$idAgents = "/subscriptions/$sub/resourceGroups/$rg/providers/Microsoft.ManagedIdentity/userAssignedIdentities/id-agents-museum-demo-frc"
$vault    = "https://kv-museum-demo-frc.vault.azure.net/secrets"
$fqdn     = "ca-workbench-museum-demo-frc.yourenv-00000000.francecentral.azurecontainerapps.io"

Write-Host "== 0. Subscription check =="
$acct = az account show --query "{name:name, id:id, tenant:tenantId}" -o json | ConvertFrom-Json
if ($acct.id -ne $sub) {
    Write-Host "Wrong subscription: $($acct.name) ($($acct.id)). Run: az account set --subscription $sub" -ForegroundColor Red
    exit 1
}
Write-Host "  $($acct.name) / tenant $($acct.tenant)"

Write-Host "== 1. Identity: attach id-agents (no-op if already attached) =="
az containerapp identity assign -n $app -g $rg --user-assigned $idAgents --output none
Write-Host "  ok"

Write-Host "== 2. Secrets: two Key Vault references read with id-agents =="
az containerapp secret set -n $app -g $rg --output none --secrets `
    "entra-client-secret=keyvaultref:$vault/workbench-client-secret,identityref:$idAgents" `
    "session-secret=keyvaultref:$vault/workbench-session-secret,identityref:$idAgents"
Write-Host "  ok"

Write-Host "== 3. Environment variables (starts a new revision) =="
az containerapp update -n $app -g $rg --output none --set-env-vars `
    "AZURE_CLIENT_ID=00000000-0000-0000-0000-000000000014" `
    "ENTRA_TENANT_ID=00000000-0000-0000-0000-000000000000" `
    "ENTRA_CLIENT_ID=00000000-0000-0000-0000-000000000011" `
    "ENTRA_CLIENT_SECRET=secretref:entra-client-secret" `
    "SESSION_SECRET=secretref:session-secret" `
    "REDIRECT_URI=https://$fqdn/auth/callback" `
    "COSMOS_ENDPOINT=https://cosmos-museum-demo-frc.documents.azure.com:443/" `
    "AUTH_MODE=entra"
Write-Host "  ok"

Write-Host "== 4. Revisions (newest first; want Succeeded / Running) =="
az containerapp revision list -n $app -g $rg `
    --query "reverse(sort_by([].{revision:name, created:properties.createdTime, provisioning:properties.provisioningState, running:properties.runningState, active:properties.active}, &created))" -o table

Write-Host "== 5. Environment variables as stored =="
az containerapp show -n $app -g $rg --query "properties.template.containers[0].env[].{name:name, value:value, secret:secretRef}" -o table

Write-Host ""
Write-Host "Next: open https://$fqdn/health - expect identity 'id-agents'."
Write-Host "Then app registration MNAR Workbench -> Authentication -> Add a platform -> Web -> https://$fqdn/auth/callback"
Write-Host "If a revision shows Failed: az containerapp logs show -n $app -g $rg --type system --tail 30"
